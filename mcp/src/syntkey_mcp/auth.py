"""Single-owner OAuth authorization code + PKCE, with explicit browser consent."""

import hashlib
import hmac
import html
import re
import secrets
import time
from urllib.parse import urlencode, urlsplit

from mcp.server.auth.provider import (OAuthAuthorizationServerProvider, AccessToken,
    AuthorizationCode, RefreshToken, RegistrationError, AuthorizeError, TokenError)
from mcp.shared.auth import OAuthToken, OAuthClientInformationFull
from starlette.responses import HTMLResponse, RedirectResponse, PlainTextResponse


class OwnerAuth(OAuthAuthorizationServerProvider):
    def __init__(self, base_url: str, password: str, accounts=None):
        self.base = base_url.rstrip("/")
        self.resource = self.base + "/mcp"
        self.password_hash = hashlib.sha256(password.encode()).digest()
        self.accounts = accounts
        self.clients = {}
        self.pending = {}
        self.codes = {}
        self.access = {}
        self.refresh = {}

    def _prune(self):
        now = time.time()
        self.pending = {k: v for k, v in self.pending.items() if v[2] > now}
        for values in (self.codes, self.access, self.refresh):
            for key, value in list(values.items()):
                if value.expires_at and value.expires_at <= now:
                    del values[key]

    async def get_client(self, client_id):
        if self.accounts:
            data = self.accounts.oauth_get('client', client_id)
            return OAuthClientInformationFull.model_validate(data) if data else None
        return self.clients.get(client_id)

    async def register_client(self, client_info):
        if (self.accounts.oauth_count('client') if self.accounts else len(self.clients)) >= 1000:
            raise RegistrationError("invalid_client_metadata", "Client registration limit reached. Contact the service operator.")
        for uri in client_info.redirect_uris or []:
            parsed = urlsplit(str(uri))
            if parsed.fragment or not re.fullmatch(r"(?:[a-zA-Z0-9.-]+|\[[0-9a-fA-F:]+\])(?::[0-9]+)?", parsed.netloc) or (
                parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost"))
            ):
                raise RegistrationError("invalid_redirect_uri", "Use HTTPS, or HTTP loopback for local testing.")
        if self.accounts:
            self.accounts.oauth_put('client', client_info.client_id, client_info.model_dump(mode='json'))
        else:
            self.clients[client_info.client_id] = client_info

    async def authorize(self, client, params):
        self._prune()
        if params.resource not in (None, self.resource):
            raise AuthorizeError("invalid_target", "Unknown MCP resource.")
        if set(params.scopes or []) - {"syntkey:control"}:
            raise AuthorizeError("invalid_scope", "Unknown scope.")
        if len(self.pending) >= 100:
            raise AuthorizeError("temporarily_unavailable", "Too many pending approvals.")
        ticket = secrets.token_urlsafe(32)
        self.pending[ticket] = (client, params, time.time() + 300, secrets.token_urlsafe(32))
        return self.base + "/approve?" + urlencode({"ticket": ticket})

    async def approval(self, request):
        self._prune()
        headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                   "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"}
        form = await request.form() if request.method == "POST" else request.query_params
        ticket = str(form.get("ticket", ""))
        entry = self.pending.get(ticket)
        if not entry:
            return PlainTextResponse("Approval expired. Start connecting again in Grok.", status_code=400, headers=headers)
        client, params, _, csrf = entry
        # Chromium applies form-action to the 303 redirect as well as the POST.
        # The SDK has already matched this URI against the client's registration.
        callback = urlsplit(str(params.redirect_uri))
        callback_origin = f"{callback.scheme}://{callback.netloc}"
        headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; "
            f"form-action 'self' {callback_origin}; frame-ancestors 'none'"
        )
        if request.method == "GET":
            identity_field = '<label>Username<input name="username" required autocomplete="username"></label>' if self.accounts else ''
            password_label = 'Password' if self.accounts else 'Operator password'
            body = f'''<!doctype html><html lang="en"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Connect Grok to SyntKey</title><style>body{{font:18px system-ui;max-width:36em;margin:40px auto;padding:20px}}input,button{{font:inherit;padding:12px;max-width:100%;box-sizing:border-box}}button{{background:#006d65;color:white;border:0}}label,input{{display:block;margin:12px 0}}</style>
<h1>Connect to SyntKey</h1><p>Allow <strong>{html.escape(client.client_name or 'this MCP client')}</strong> to request keyboard actions through your SyntKey bridge.</p>
<p>Actions work only while you have explicitly started the Grok bridge in SyntKey. The connector cannot see the host screen.</p>
<p>Return address: <code>{html.escape(str(params.redirect_uri))}</code></p>
<form method="post"><input type="hidden" name="ticket" value="{html.escape(ticket)}">{identity_field}<label>{password_label}<input type="password" name="password" required autocomplete="current-password"></label><button type="submit">Authorize connector</button></form></html>'''
            response = HTMLResponse(body, headers=headers)
            response.set_cookie("syntkey_approval", csrf, secure=self.base.startswith("https:"), httponly=True, samesite="strict", max_age=300, path="/approve")
            return response
        password = str(form.get("password", ""))
        cookie = request.cookies.get("syntkey_approval", "")
        subject = None
        if hmac.compare_digest(cookie, csrf):
            if self.accounts:
                subject = self.accounts.authenticate(str(form.get('username', '')), password)
            elif hmac.compare_digest(hashlib.sha256(password.encode()).digest(), self.password_hash):
                subject = 'operator'
        if not subject:
            self.pending.pop(ticket, None)
            return PlainTextResponse("Approval denied. Check your credentials and reconnect in Grok.", status_code=403, headers=headers)
        self.pending.pop(ticket)
        code = secrets.token_urlsafe(32)
        self.codes[code] = AuthorizationCode(code=code, scopes=params.scopes or ["syntkey:control"],
            expires_at=time.time() + 60, client_id=client.client_id, code_challenge=params.code_challenge,
            redirect_uri=params.redirect_uri, redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
            resource=self.resource, subject=subject)
        args = {"code": code, "iss": self.base}
        if params.state is not None:
            args["state"] = params.state
        uri = str(params.redirect_uri)
        response = RedirectResponse(uri + ("&" if "?" in uri else "?") + urlencode(args), status_code=303, headers=headers)
        response.delete_cookie("syntkey_approval", path="/approve")
        return response

    async def load_authorization_code(self, client, authorization_code):
        self._prune()
        code = self.codes.get(authorization_code)
        return code if code and code.client_id == client.client_id else None

    def _tokens(self, client_id, scopes, subject="operator"):
        self._prune()
        if (self.accounts.oauth_count('access') if self.accounts else len(self.access)) >= 10000:
            raise TokenError("invalid_grant", "Token limit reached. Reconnect later.")
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        access_data = AccessToken(token=access, client_id=client_id, scopes=scopes,
            expires_at=int(time.time()) + 3600, resource=self.resource, subject=subject, claims={"iss": self.base})
        refresh_data = RefreshToken(token=refresh, client_id=client_id, scopes=scopes,
            expires_at=int(time.time()) + 86400, resource=self.resource, subject=subject)
        if self.accounts:
            for kind, token, value in [('access', access, access_data), ('refresh', refresh, refresh_data)]:
                self.accounts.oauth_put(kind, token, value.model_dump(mode='json', exclude={'token'}), value.expires_at)
        else:
            self.access[access] = access_data
            self.refresh[refresh] = refresh_data
        return OAuthToken(access_token=access, refresh_token=refresh, expires_in=3600, scope=" ".join(scopes))

    async def exchange_authorization_code(self, client, authorization_code):
        code = self.codes.pop(authorization_code.code, None)
        if not code or code.client_id != client.client_id or code.expires_at <= time.time():
            raise TokenError("invalid_grant", "Code expired or already used.")
        if self.accounts and not self.accounts.active(code.subject):
            raise TokenError('invalid_grant', 'Account is unavailable.')
        return self._tokens(client.client_id, code.scopes, code.subject)

    async def load_refresh_token(self, client, refresh_token):
        self._prune()
        if self.accounts:
            data = self.accounts.oauth_get('refresh', refresh_token)
            token = RefreshToken.model_validate({**data, 'token': refresh_token}) if data else None
            if token and not self.accounts.active(token.subject):
                return None
        else:
            token = self.refresh.get(refresh_token)
        return token if token and token.client_id == client.client_id else None

    async def exchange_refresh_token(self, client, refresh_token, scopes):
        if self.accounts:
            data = self.accounts.oauth_get('refresh', refresh_token.token, consume=True)
            token = RefreshToken.model_validate({**data, 'token': refresh_token.token}) if data else None
        else:
            token = self.refresh.pop(refresh_token.token, None)
        if not token or token.client_id != client.client_id or token.expires_at <= time.time() or set(scopes) - set(token.scopes):
            raise TokenError("invalid_grant", "Invalid refresh token.")
        if self.accounts and not self.accounts.active(token.subject):
            raise TokenError('invalid_grant', 'Account is unavailable.')
        return self._tokens(client.client_id, scopes, token.subject)

    async def load_access_token(self, token):
        self._prune()
        if self.accounts:
            data = self.accounts.oauth_get('access', token)
            if not data or not self.accounts.active(data.get('subject', '')):
                return None
            return AccessToken.model_validate({**data, 'token': token})
        return self.access.get(token)

    async def revoke_token(self, token):
        if self.accounts:
            self.accounts.oauth_delete('access', token.token)
            self.accounts.oauth_delete('refresh', token.token)
        self.access.pop(token.token, None)
        self.refresh.pop(token.token, None)
