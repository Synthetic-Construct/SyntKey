"""Small server-rendered account portal. No third-party scripts or tracking."""

import hmac
import html
import secrets
import qrcode
import qrcode.image.svg
from urllib.parse import urlencode

from starlette.responses import HTMLResponse, RedirectResponse, JSONResponse


class Portal:
    def __init__(self, base, accounts, revoke):
        self.base, self.accounts, self.revoke = base, accounts, revoke
        self.secure = base.startswith('https:')

    @staticmethod
    def page(content, status=200):
        return HTMLResponse('''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SyntKey Connect</title>
<style>body{font:17px system-ui;background:#f3f6f7;color:#172826;margin:0}main{max-width:640px;margin:36px auto;padding:24px}
header{color:#006d65;font-weight:750;font-size:30px}section{background:white;border:1px solid #dce5e3;border-radius:20px;padding:24px;margin:20px 0}
input,button{box-sizing:border-box;font:inherit;padding:12px;border-radius:10px;width:100%;margin:8px 0}input{border:1px solid #9aaca7}button{border:0;background:#006d65;color:white;cursor:pointer}
a{color:#006d65}code{overflow-wrap:anywhere}.code{font:700 30px monospace;letter-spacing:3px}.notice{padding:16px;background:#e4f0ed;border-radius:12px}</style>
<main><header>SyntKey <small>Connect</small></header>''' + content + '</main></html>', status_code=status,
            headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
                'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
                'X-Content-Type-Options': 'nosniff'})

    async def handle(self, request):
        csrf = request.cookies.get('syntkey_csrf') or secrets.token_urlsafe(32)
        user = self.accounts.session_user(request.cookies.get('syntkey_session', ''))
        message, pairing = '', None
        invitation = request.query_params.get('invite', '')
        if request.method == 'POST':
            form = await request.form()
            if not hmac.compare_digest(str(form.get('csrf', '')), csrf):
                return self.page('<p>Page expired. Open your account again.</p>', 403)
            ip = request.client.host if request.client else 'unknown'
            if self.accounts.limited('portal:' + ip, 60):
                return self.page('<p>Too many attempts. Wait a minute and try again.</p>', 429)
            action = form.get('action')
            try:
                if action == 'join':
                    invitation = str(form.get('invite', ''))
                    if form.get('password') != form.get('confirm'):
                        raise ValueError('The passwords do not match.')
                    user = self.accounts.join(invitation, str(form.get('username', '')), str(form.get('password', '')))
                elif action == 'login':
                    user = self.accounts.authenticate(str(form.get('username', '')), str(form.get('password', '')))
                    if not user:
                        raise ValueError('Sign-in failed. Check your username and password, or wait before trying again.')
                elif not user:
                    raise ValueError('Sign in before managing your device.')
                elif action == 'pair':
                    pairing = self.accounts.pairing_code(user)
                elif action == 'revoke':
                    self.accounts.revoke_device(user)
                    self.revoke(user)
                    message = 'Your Master device is disconnected. Pair again to restore access.'
                elif action == 'logout':
                    self.accounts.logout(request.cookies.get('syntkey_session', ''))
                    response = RedirectResponse('/', status_code=303)
                    response.delete_cookie('syntkey_session', path='/')
                    return response
                else:
                    raise ValueError('Unknown action.')
                if action in ('join', 'login'):
                    response = RedirectResponse('/', status_code=303)
                    response.set_cookie('syntkey_session', self.accounts.session(user), secure=self.secure,
                        httponly=True, samesite='strict', max_age=43200, path='/')
                    return response
            except ValueError as error:
                message = str(error)
        hidden = f'<input type="hidden" name="csrf" value="{html.escape(csrf)}">'
        content = f'<p class="notice">{html.escape(message)}</p>' if message else ''
        if user:
            content += f'''<section><h1>Connect your Master app</h1><p>Open SyntKey on your phone, select Grok, and enter a pairing code. One Master app can be linked to this account at a time.</p>
<form method="post">{hidden}<input type="hidden" name="action" value="pair"><button>Create pairing code</button></form>'''
            if pairing:
                formatted = pairing[:5] + '-' + pairing[5:]
                link = 'syntkey://connect?' + urlencode({'server': self.base, 'code': pairing})
                qr = qrcode.make(link, image_factory=qrcode.image.svg.SvgPathFillImage).to_string(encoding='unicode')
                content += f'<p class="code">{formatted}</p><p>Valid for 10 minutes, once. Linking replaces your previous Master connection.</p><p><a href="{html.escape(link)}">Open in SyntKey on this phone</a></p>'
                content += '<p>Or scan this code in the SyntKey app:</p>' + qr
            content += f'''</section><section><h2>Connect Grok</h2><p>Add a custom connector named <strong>SyntKey</strong> with this URL:</p><p><code>{html.escape(self.base)}/mcp</code></p>
<p>Sign in with your SyntKey username and password. In the Master app, connect your board and press Start. The app always asks you to authorize the host first.</p></section>
<section><h2>Manage access</h2><form method="post">{hidden}<input type="hidden" name="action" value="revoke"><button>Disconnect Master device</button></form>
<form method="post">{hidden}<input type="hidden" name="action" value="logout"><button>Sign out</button></form></section>'''
        elif invitation:
            content += f'''<section><h1>Join the SyntKey beta</h1><form method="post">{hidden}<input type="hidden" name="action" value="join"><input type="hidden" name="invite" value="{html.escape(invitation)}">
<label>Choose a username<input name="username" autocomplete="username" minlength="3" maxlength="48" required></label>
<label>Password<input type="password" name="password" autocomplete="new-password" minlength="12" maxlength="256" required></label>
<label>Confirm password<input type="password" name="confirm" autocomplete="new-password" required></label><button>Create account</button></form></section>'''
        else:
            content += f'''<section><h1>Sign in to SyntKey</h1><form method="post">{hidden}<input type="hidden" name="action" value="login">
<label>Username<input name="username" autocomplete="username" required></label><label>Password<input type="password" name="password" autocomplete="current-password" required></label><button>Sign in</button></form>
<p>New here? Ask the service operator for a beta invitation. For password recovery, contact the operator.</p></section>'''
        response = self.page(content)
        response.set_cookie('syntkey_csrf', csrf, secure=self.secure, httponly=True, samesite='strict', max_age=43200, path='/')
        return response

    async def claim(self, request):
        ip = request.client.host if request.client else 'unknown'
        if self.accounts.limited('claim:' + ip, 30):
            return JSONResponse({'error': 'Too many attempts. Wait a minute.'}, status_code=429)
        try:
            data = await request.json()
            user, key = self.accounts.claim(str(data['code']))
            self.revoke(user)
            return JSONResponse({'server_url': self.base, 'bridge_key': key}, headers={'Cache-Control': 'no-store'})
        except (ValueError, KeyError, TypeError):
            return JSONResponse({'error': 'Code expired or invalid. Create a new code in your account.'}, status_code=400)
