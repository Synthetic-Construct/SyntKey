"""Exercise public OAuth and read-only MCP calls; never issue a HID action."""

import base64
import hashlib
import json
from pathlib import Path
import secrets
from urllib.parse import parse_qs, urlsplit

import httpx


def main():
    config = json.loads((Path(__file__).resolve().parents[1] / '.state/config.json').read_text())
    base = config['public_url']
    with httpx.Client(base_url=base, timeout=30, follow_redirects=False) as client:
        assert client.get('/health').status_code == 200
        assert client.post('/mcp', json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}).status_code == 401
        assert client.post('/bridge/session', json={'status': {}}).status_code == 401
        metadata = client.get('/.well-known/oauth-authorization-server')
        assert metadata.status_code == 200
        assert metadata.json()['issuer'].rstrip('/') == base
        registered = client.post('/register', json={'client_name': 'SyntKey read-only connection check',
            'redirect_uris': ['http://127.0.0.1:8765/callback'], 'token_endpoint_auth_method': 'none',
            'grant_types': ['authorization_code', 'refresh_token'], 'response_types': ['code']})
        assert registered.status_code == 201, f'Registration HTTP {registered.status_code}'
        client_id = registered.json()['client_id']
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        state = secrets.token_urlsafe(24)
        auth = client.get('/authorize', params={'client_id': client_id, 'response_type': 'code',
            'redirect_uri': 'http://127.0.0.1:8765/callback', 'scope': 'syntkey:control', 'state': state,
            'code_challenge': challenge, 'code_challenge_method': 'S256', 'resource': base + '/mcp'})
        assert auth.status_code in (302, 307), f'Authorize HTTP {auth.status_code}'
        approval_url = auth.headers['location']
        # Never submit the private password to a redirected third-party origin.
        assert urlsplit(approval_url).netloc == urlsplit(base).netloc
        assert client.get(approval_url).status_code == 200
        ticket = parse_qs(urlsplit(approval_url).query)['ticket'][0]
        approved = client.post('/approve', data={'ticket': ticket, 'password': config['owner_password']})
        assert approved.status_code == 303, f'Consent HTTP {approved.status_code}'
        query = parse_qs(urlsplit(approved.headers['location']).query)
        assert query['state'] == [state]
        token = client.post('/token', data={'grant_type': 'authorization_code', 'client_id': client_id,
            'code': query['code'][0], 'code_verifier': verifier, 'redirect_uri': 'http://127.0.0.1:8765/callback',
            'resource': base + '/mcp'})
        assert token.status_code == 200, f'Token HTTP {token.status_code}'
        tokens = token.json()
        try:
            headers = {'Authorization': 'Bearer ' + tokens['access_token'], 'Accept': 'application/json, text/event-stream'}
            initialized = client.post('/mcp', headers=headers, json={'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                'params': {'protocolVersion': '2025-11-25', 'capabilities': {}, 'clientInfo': {'name': 'syntkey-check', 'version': '1'}}})
            assert initialized.status_code == 200
            headers['MCP-Protocol-Version'] = initialized.json()['result']['protocolVersion']
            tools = client.post('/mcp', headers=headers, json={'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'})
            assert tools.status_code == 200
            names = [tool['name'] for tool in tools.json()['result']['tools']]
            assert set(names) == {'get_device_status', 'set_control', 'open_terminal', 'type_text', 'press_key', 'press_shortcut', 'request_operator_help'}
            status = client.post('/mcp', headers=headers, json={'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
                'params': {'name': 'get_device_status', 'arguments': {}}})
            assert status.status_code == 200
            report = json.loads(status.json()['result']['content'][0]['text'])
            assert report['screen_verified'] is False
            print('Public HTTPS, unauthorized-access rejection, OAuth consent/PKCE, MCP initialization and 7 tools: PASS')
            print('Bridge online:', report['bridge_online'])
            print('No HID actions were requested. Grok and physical phone acceptance are still separate checks.')
        finally:
            for name in ('access_token', 'refresh_token'):
                client.post('/revoke', data={'client_id': client_id, 'token': tokens[name], 'token_type_hint': name})


if __name__ == '__main__':
    main()
