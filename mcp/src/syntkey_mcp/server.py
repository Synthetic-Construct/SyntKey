"""Run a single-owner MCP server and a separately authenticated Master relay."""

import argparse
import hmac
import json
import os
import secrets
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import uvicorn
from mcp.server import MCPServer
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from .auth import OwnerAuth
from .broker import Broker, RelayError
from .accounts import Accounts
from .portal import Portal


class RequestLimit:
    def __init__(self, app, accounts=None):
        self.app = app
        self.accounts = accounts

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if self.accounts and scope.get('path') in ('/register', '/authorize', '/approve'):
            path = scope['path']
            ip = (scope.get('client') or ('unknown',))[0]
            limit, period = (20, 600) if path == '/register' else (120, 60)
            if self.accounts.limited('oauth:' + path + ':' + ip, limit, period):
                return await JSONResponse({'error': 'Too many authentication attempts. Try later.'}, status_code=429)(scope, receive, send)
        if len(scope.get("query_string", b"")) > 8192:
            return await JSONResponse({"error": "Request too large"}, status_code=413)(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > 16384:
                return await JSONResponse({"error": "Request too large"}, status_code=413)(scope, receive, send)
            if not message.get("more_body", False):
                break
        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


def build_app(config: dict, state_dir: Path):
    base = config["public_url"].rstrip("/")
    parsed = urlsplit(base)
    if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost")):
        raise ValueError("Use a public HTTPS origin, or HTTP loopback for local tests.")
    if not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise ValueError("public_url must be an origin without a path, query or credentials.")
    for key in ("owner_password", "bridge_key"):
        if len(config[key]) < 32:
            raise ValueError(f"{key} must contain at least 32 characters.")
    state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    broker = Broker(state_dir / "operations.sqlite")
    os.chmod(state_dir / "operations.sqlite", 0o600)
    accounts = Accounts(state_dir / 'accounts.sqlite') if config.get('mode') == 'hosted' else None
    brokers = {}

    def user_broker(user):
        if not accounts or not accounts.active(user):
            raise ValueError('Account is unavailable.')
        if user not in brokers:
            directory = state_dir / 'users' / user
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            brokers[user] = Broker(directory / 'operations.sqlite')
            os.chmod(directory / 'operations.sqlite', 0o600)
        return brokers[user]

    def tool_broker():
        if not accounts:
            return broker
        token = get_access_token()
        if not token or not token.subject:
            raise ValueError('Sign in to SyntKey before using tools.')
        return user_broker(token.subject)

    def revoke_device(user):
        current = brokers.get(user)
        if current:
            current._end_pending('The operator replaced or revoked the Master device. Inspect the host.')
            current.session = None
            current.status = {}
            current.ready.set()

    provider = OwnerAuth(base, config["owner_password"], accounts)
    portal = Portal(base, accounts, revoke_device) if accounts else None
    server = MCPServer("SyntKey", version="0.4.0", auth_server_provider=provider,
        instructions=("SyntKey controls a physical USB host through a Master app and ESP32. Start with get_device_status. "
            "Every HID action needs a fresh UUID operation_id; reuse that ID only to retrieve the same attempt, never to replay it. "
            "Never automatically retry uncertain actions. USB acknowledgements are NOT screen observations. "
            "Use request_operator_help when you need screen contents, credentials, missing host information or a physical action. "
            "You cannot read the screen. Do not claim a terminal opened or a command succeeded without operator confirmation. "
            "Typing does not press Enter. Control must be explicitly enabled and expires after 120 seconds."),
        auth=AuthSettings(issuer_url=base, resource_server_url=base + "/mcp", validate_token_resource=True,
            required_scopes=["syntkey:control"],
            client_registration_options=ClientRegistrationOptions(enabled=True, valid_scopes=["syntkey:control"], default_scopes=["syntkey:control"]),
            revocation_options=RevocationOptions(enabled=True)))
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=True)

    @server.tool(annotations=read)
    async def get_device_status() -> dict:
        """Read the Master bridge's reported host, USB/control state and configured terminal shortcut. No screen access."""
        return tool_broker().device_status()

    @server.tool(annotations=write)
    async def set_control(operation_id: str, enabled: bool) -> dict:
        """Explicitly enable a 120-second input window or disable it within the operator-authorized bridge session. Does not type."""
        return await tool_broker().execute(operation_id, "control", {"enabled": enabled})

    @server.tool(annotations=write)
    async def open_terminal(operation_id: str) -> dict:
        """Open a terminal using the operator's host profile. Windows uses Win+R, cmd, Enter; other profiles use the configured shortcut. Result is sent_unverified, never proof that a terminal opened."""
        return await tool_broker().execute(operation_id, "open_terminal", {})

    @server.tool(annotations=write)
    async def type_text(operation_id: str, text: str) -> dict:
        """Type 1–1024 printable ASCII characters into the focused field. Spaces/punctuation work; newlines, accents and emoji do not. Never adds Enter."""
        if not 1 <= len(text) <= 1024 or any(ord(c) < 32 or ord(c) > 126 for c in text):
            return Broker._failure("Use 1–1024 printable ASCII characters. Use press_key for Enter. No text was dispatched.")
        return await tool_broker().execute(operation_id, "text", {"text": text})

    @server.tool(annotations=write)
    async def press_key(operation_id: str, key: Literal["ENTER", "ESC", "BACKSPACE", "TAB", "LEFT", "RIGHT", "UP", "DOWN"]) -> dict:
        """Tap and release one key. ENTER may execute a terminal command; use only for the user's intended action."""
        return await tool_broker().execute(operation_id, "key", {"key": key})

    @server.tool(annotations=write)
    async def press_shortcut(operation_id: str, modifiers: list[Literal["CTRL", "ALT", "SHIFT", "SUPER"]], key: str) -> dict:
        """Tap and release a keyboard shortcut. Key: A–Z, 0–9, F1–F12, ENTER, ESC, TAB, SPACE, BACKSPACE, DELETE, arrows, HOME, END, PAGEUP, PAGEDOWN. Host layout matters."""
        keys = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") | {f"F{i}" for i in range(1, 13)} | {"ENTER", "ESC", "TAB", "SPACE", "BACKSPACE", "DELETE", "LEFT", "RIGHT", "UP", "DOWN", "HOME", "END", "PAGEUP", "PAGEDOWN"}
        if key.upper() not in keys or len(modifiers) > 4 or len(set(modifiers)) != len(modifiers):
            return Broker._failure("Unsupported shortcut. Nothing was dispatched.")
        return await tool_broker().execute(operation_id, "shortcut", {"modifiers": modifiers, "key": key.upper()})

    @server.tool(annotations=read)
    async def request_operator_help(question: str) -> dict:
        """Return a question that you must present to the operator in this Grok chat. Wait for their actual reply; this tool does not obtain an answer."""
        return {"status": "operator_required", "question": question[:2000], "screen_verified": False,
                "instruction": "Ask this question in the chat and wait for the operator. Do not infer an answer."}

    @server.custom_route("/approve", methods=["GET", "POST"])
    async def approve(request: Request):
        return await provider.approval(request)

    @server.custom_route("/health", methods=["GET"])
    async def health(_request: Request):
        return JSONResponse({"service": "SyntKey MCP", "version": "0.1.0"})

    @server.custom_route('/', methods=['GET', 'POST'])
    async def account_portal(request: Request):
        if portal:
            return await portal.handle(request)
        return JSONResponse({'service': 'SyntKey MCP', 'mode': 'single-owner', 'mcp_path': '/mcp'})

    @server.custom_route('/pair/claim', methods=['POST'])
    async def pair_claim(request: Request):
        if not portal:
            return JSONResponse({'error': 'Use Advanced setup for this single-owner server.'}, status_code=404)
        return await portal.claim(request)

    @server.custom_route("/bridge/{action}", methods=["POST"])
    async def bridge(request: Request):
        auth = request.headers.get("authorization", "")
        user = accounts.device_user(auth[7:]) if accounts and auth.startswith('Bearer ') else None
        authorized = bool(user) if accounts else hmac.compare_digest(auth, "Bearer " + config["bridge_key"])
        if not authorized:
            return JSONResponse({"error": "Bridge authentication required"}, status_code=401)
        target = user_broker(user) if accounts else broker
        try:
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError("Expected an object")
            action = request.path_params["action"]
            if action in ("session", "poll"):
                status = data.get("status")
                if not isinstance(status, dict) or len(json.dumps(status)) > 4096:
                    raise ValueError("Invalid device status")
            if action == "session":
                result = target.register(status)
            elif action == "poll":
                result = await target.poll(str(data["session"]), status)
            elif action == "result":
                result_data = data["result"]
                if not isinstance(result_data, dict) or result_data.get("status") not in ("sent_unverified", "control_updated", "operator_required"):
                    raise ValueError("Invalid result")
                target.result(str(data["session"]), str(data["id"]), result_data)
                result = {"accepted": True}
            elif action == "stop":
                target.stop(str(data["session"]))
                result = {"stopped": True}
            else:
                return JSONResponse({"error": "Unknown action"}, status_code=404)
            return JSONResponse(result, headers={"Cache-Control": "no-store"})
        except RelayError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
        except (ValueError, KeyError, TypeError):
            return JSONResponse({"error": "Invalid bridge request"}, status_code=400)

    app = server.streamable_http_app(stateless_http=True, json_response=True, max_request_body_size=16384,
        transport_security=TransportSecuritySettings(allowed_hosts=[parsed.netloc, "127.0.0.1:*", "localhost:*"],
            allowed_origins=[base, "https://grok.com"]))
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[parsed.hostname, "127.0.0.1", "localhost", "testserver"])
    app.add_middleware(RequestLimit, accounts=accounts)
    app.state.broker = broker
    app.state.owner_auth = provider
    app.state.accounts = accounts
    app.state.user_broker = user_broker
    def close():
        broker.close()
        for item in brokers.values():
            item.close()
        if accounts:
            accounts.close()
    app.state.close = close
    return app


def main():
    parser = argparse.ArgumentParser(description="SyntKey MCP relay")
    parser.add_argument("--state-dir", type=Path, default=Path(__file__).resolve().parents[2] / ".state")
    parser.add_argument("--public-url", help="HTTPS origin for the Grok connector; preserves existing secrets")
    parser.add_argument("--init-only", action="store_true")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--hosted', action='store_true', help='Enable invitation-only accounts and app pairing')
    parser.add_argument('--trusted-proxy', help='Trusted reverse proxy IP(s), comma separated; enables forwarded headers')
    args = parser.parse_args()
    os.umask(0o077)
    args.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = args.state_dir / "config.json"
    config = json.loads(path.read_text()) if path.exists() else {
        "owner_password": secrets.token_urlsafe(32), "bridge_key": secrets.token_urlsafe(32), "public_url": "http://127.0.0.1:8787"}
    if args.public_url:
        config["public_url"] = args.public_url.rstrip("/")
    if args.hosted:
        config['mode'] = 'hosted'
    path.write_text(json.dumps(config, indent=2) + "\n")
    os.chmod(path, 0o600)
    if config.get('mode') == 'hosted':
        print(f"SyntKey account portal: {config['public_url']}\nCreate an invitation with syntkey-admin.", flush=True)
    else:
        setup = {"server_url": config["public_url"], "bridge_key": config["bridge_key"]}
        (args.state_dir / "device-setup.json").write_text(json.dumps(setup, indent=2) + "\n")
        (args.state_dir / "operator.txt").write_text("SyntKey Grok connector setup\n\nMCP URL: " + config["public_url"] + "/mcp\nOperator password: " + config["owner_password"] + "\n\nImport device-setup.json in the SyntKey app. Keep both files private.\n")
        print(f"Private operator instructions: {args.state_dir / 'operator.txt'}", flush=True)
    if not args.init_only:
        app = build_app(config, args.state_dir)
        try:
            uvicorn.run(app, host=args.host, port=args.port, access_log=False,
                        proxy_headers=bool(args.trusted_proxy), forwarded_allow_ips=args.trusted_proxy or '')
        finally:
            app.state.close()


if __name__ == "__main__":
    main()
