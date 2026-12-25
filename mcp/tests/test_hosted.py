import asyncio
import base64
import hashlib
import json
import uuid
from contextlib import asynccontextmanager
from urllib.parse import parse_qs, urlsplit

import httpx

from syntkey_mcp.server import build_app

CONFIG = {'public_url': 'http://127.0.0.1:8787', 'owner_password': 'owner-' * 8,
          'bridge_key': 'bridge-' * 8, 'mode': 'hosted'}


@asynccontextmanager
async def opened(path):
    app = build_app(CONFIG, path)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=CONFIG['public_url']) as client:
            yield client, app
    app.state.close()


async def credentials(client, app, login):
    accounts = app.state.accounts
    user = accounts.join(accounts.invite(), login, 'a long test password')
    code = accounts.pairing_code(user)
    response = await client.post('/pair/claim', json={'code': code})
    assert response.status_code == 200
    key = response.json()['bridge_key']
    assert (await client.post('/pair/claim', json={'code': code})).status_code == 400
    bridge_headers = {'Authorization': 'Bearer ' + key}
    registration = await client.post('/register', json={'client_name': 'Hosted test',
        'redirect_uris': ['https://grok.com/callback'], 'token_endpoint_auth_method': 'none',
        'grant_types': ['authorization_code', 'refresh_token'], 'response_types': ['code']})
    client_id = registration.json()['client_id']
    verifier = 'x' * 64
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    authorized = await client.get('/authorize', params={'client_id': client_id, 'response_type': 'code',
        'redirect_uri': 'https://grok.com/callback', 'scope': 'syntkey:control', 'state': 'test',
        'code_challenge': challenge, 'code_challenge_method': 'S256', 'resource': CONFIG['public_url'] + '/mcp'})
    url = authorized.headers['location']
    page = await client.get(url)
    assert 'Username' in page.text
    ticket = parse_qs(urlsplit(url).query)['ticket'][0]
    approved = await client.post('/approve', data={'ticket': ticket, 'username': login, 'password': 'a long test password'})
    assert approved.status_code == 303
    code = parse_qs(urlsplit(approved.headers['location']).query)['code'][0]
    response = await client.post('/token', data={'grant_type': 'authorization_code', 'client_id': client_id,
        'code': code, 'code_verifier': verifier, 'redirect_uri': 'https://grok.com/callback',
        'resource': CONFIG['public_url'] + '/mcp'})
    assert response.status_code == 200, response.text
    token = response.json()['access_token']
    return user, bridge_headers, {'Authorization': 'Bearer ' + token,
        'Accept': 'application/json, text/event-stream', 'MCP-Protocol-Version': '2025-11-25'}


async def tool(client, headers, name, arguments=None):
    response = await client.post('/mcp', headers=headers, json={'jsonrpc': '2.0', 'id': 1,
        'method': 'tools/call', 'params': {'name': name, 'arguments': arguments or {}}})
    assert response.status_code == 200, response.text
    return json.loads(response.json()['result']['content'][0]['text'])


async def test_accounts_cannot_read_or_control_each_others_devices(tmp_path):
    async with opened(tmp_path) as (client, app):
        a, bridge_a, grok_a = await credentials(client, app, 'alice')
        b, bridge_b, grok_b = await credentials(client, app, 'bob')
        sa = (await client.post('/bridge/session', headers=bridge_a, json={'status': {'host_name': 'Alice host'}})).json()['session']
        sb = (await client.post('/bridge/session', headers=bridge_b, json={'status': {'host_name': 'Bob host'}})).json()['session']
        assert (await tool(client, grok_a, 'get_device_status'))['device']['host_name'] == 'Alice host'
        assert (await tool(client, grok_b, 'get_device_status'))['device']['host_name'] == 'Bob host'
        assert (await client.post('/bridge/poll', headers=bridge_b, json={'session': sa, 'status': {}})).status_code == 409
        op = str(uuid.uuid4())
        pending = asyncio.create_task(tool(client, grok_a, 'type_text', {'operation_id': op, 'text': 'Alice only'}))
        app.state.user_broker(b).poll_timeout = .01
        result = await client.post('/bridge/poll', headers=bridge_b, json={'session': sb, 'status': {}})
        assert result.json()['command'] is None
        delivered = (await client.post('/bridge/poll', headers=bridge_a, json={'session': sa, 'status': {}})).json()['command']
        assert delivered['arguments']['text'] == 'Alice only'
        assert (await client.post('/bridge/result', headers=bridge_b, json={'session': sb, 'id': op,
            'result': {'status': 'sent_unverified'}})).status_code == 409
        await client.post('/bridge/result', headers=bridge_a, json={'session': sa, 'id': op,
            'result': {'status': 'sent_unverified', 'completed': 10}})
        assert (await pending)['completed'] == 10
        assert app.state.user_broker(b).db.execute('SELECT COUNT(*) FROM operations').fetchone()[0] == 0
        assert (await client.post('/bridge/session', headers={'Authorization': 'Bearer ' + CONFIG['bridge_key']}, json={'status': {}})).status_code == 401


async def test_repair_revokes_old_master_and_restart_preserves_account_tokens(tmp_path):
    async with opened(tmp_path) as (client, app):
        user, old_bridge, grok = await credentials(client, app, 'alice')
        session = (await client.post('/bridge/session', headers=old_bridge, json={'status': {}})).json()['session']
        code = app.state.accounts.pairing_code(user)
        key = (await client.post('/pair/claim', json={'code': code})).json()['bridge_key']
        bridge = {'Authorization': 'Bearer ' + key}
        assert (await client.post('/bridge/poll', headers=old_bridge, json={'session': session, 'status': {}})).status_code == 401
        assert (await tool(client, grok, 'get_device_status'))['bridge_online'] is False
    async with opened(tmp_path) as (client, app):
        assert (await client.post('/bridge/session', headers=bridge, json={'status': {'host_name': 'Restored'}})).status_code == 200
        assert (await tool(client, grok, 'get_device_status'))['device']['host_name'] == 'Restored'
        # Credentials and tokens are indexed by hashes, not stored as raw bearer secrets.
        raw = (tmp_path / 'accounts.sqlite').read_bytes()
        assert key.encode() not in raw
        assert grok['Authorization'][7:].encode() not in raw


async def test_portal_requires_invitation_and_csrf(tmp_path):
    async with opened(tmp_path) as (client, app):
        page = await client.get('/')
        assert page.status_code == 200
        assert (await client.post('/', data={'action': 'join', 'username': 'alice', 'password': 'a long password'})).status_code == 403
        csrf = client.cookies.get('syntkey_csrf')
        invite = app.state.accounts.invite()
        response = await client.post('/', data={'action': 'join', 'csrf': csrf, 'invite': invite,
            'username': 'alice', 'password': 'a long password', 'confirm': 'a long password'})
        assert response.status_code == 303
        assert 'Connect your Master app' in (await client.get('/')).text
        page = await client.post('/', data={'action': 'pair', 'csrf': csrf})
        assert 'Open in SyntKey' in page.text
        assert '<svg' in page.text
        response = await client.post('/', data={'action': 'logout', 'csrf': csrf})
        assert response.status_code == 303
        assert 'Sign in to SyntKey' in (await client.get('/')).text


async def test_account_recovery_revokes_other_credentials(tmp_path):
    async with opened(tmp_path) as (client, app):
        user, bridge, grok = await credentials(client, app, 'alice')
        accounts = app.state.accounts
        cookie = accounts.session(user)
        code = accounts.pairing_code(user)
        accounts.manage_user('alice', password='a replacement password')
        assert accounts.authenticate('alice', 'a long test password') is None
        assert accounts.authenticate('alice', 'a replacement password') == user
        assert accounts.session_user(cookie) is None
        assert accounts.oauth_get('access', grok['Authorization'][7:]) is None
        assert (await client.post('/bridge/session', headers=bridge, json={'status': {}})).status_code == 401
        assert (await client.post('/pair/claim', json={'code': code})).status_code == 400
        accounts.manage_user('alice', disable=True)
        assert accounts.authenticate('alice', 'a replacement password') is None
