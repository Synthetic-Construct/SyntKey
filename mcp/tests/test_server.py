import base64
import asyncio
import json
import uuid
from contextlib import asynccontextmanager
import hashlib
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from syntkey_mcp.server import build_app


@pytest.fixture
def client(tmp_path):
    @asynccontextmanager
    async def opened():
        app = build_app({"public_url": "http://127.0.0.1:8787", "owner_password": "owner-" * 8, "bridge_key": "bridge-" * 8}, tmp_path)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8787") as c:
                yield c, app
        app.state.broker.close()
    return opened


async def authorization_code(c, password="owner-" * 8, redirect_uri="https://grok.com/callback"):
    registration = await c.post("/register", json={"client_name": "Test Grok", "redirect_uris": [redirect_uri], "token_endpoint_auth_method": "none", "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]})
    assert registration.status_code == 201, registration.text
    client_id = registration.json()["client_id"]
    verifier = "v" * 64
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    response = await c.get("/authorize", params={"client_id": client_id, "response_type": "code", "redirect_uri": redirect_uri, "scope": "syntkey:control", "state": "state123", "code_challenge": challenge, "code_challenge_method": "S256", "resource": "http://127.0.0.1:8787/mcp"})
    assert response.status_code in (302, 307), response.text
    approval_url = response.headers["location"]
    page = await c.get(approval_url)
    assert page.status_code == 200
    callback = urlsplit(redirect_uri)
    policy = page.headers['content-security-policy']
    assert f"form-action 'self' {callback.scheme}://{callback.netloc};" in policy
    ticket = parse_qs(urlsplit(approval_url).query)["ticket"][0]
    approved = await c.post("/approve", data={"ticket": ticket, "password": password})
    assert approved.headers['content-security-policy'] == policy
    return client_id, verifier, approved


@pytest.mark.parametrize('redirect_uri', [
    'https://grok.com/callback?flow=connector',
    'https://auth.example.test:8443/oauth/callback',
    'http://127.0.0.1:8765/callback',
])
async def test_consent_policy_allows_only_the_registered_callback_origin(client, redirect_uri):
    async with client() as (c, app):
        client_id, _, response = await authorization_code(c, redirect_uri=redirect_uri)
        assert response.status_code == 303
        policy = dict(part.strip().split(' ', 1) for part in response.headers['content-security-policy'].split(';') if part.strip())
        callback = urlsplit(redirect_uri)
        assert policy['form-action'].split() == ["'self'", f'{callback.scheme}://{callback.netloc}']
        assert policy['default-src'] == "'none'"
        assert policy['frame-ancestors'] == "'none'"
        rejected = await c.get('/authorize', params={'client_id': client_id, 'response_type': 'code',
            'redirect_uri': 'https://unregistered.example/callback', 'scope': 'syntkey:control',
            'code_challenge': 'v' * 43, 'code_challenge_method': 'S256'})
        assert rejected.status_code == 400


@pytest.mark.parametrize('redirect_uri', [
    'https://example.com;form-action/callback',
    'https://user@example.com/callback',
    'http://example.com/callback',
])
async def test_unsafe_callback_origin_cannot_enter_consent_policy(client, redirect_uri):
    async with client() as (c, app):
        response = await c.post('/register', json={'redirect_uris': [redirect_uri],
            'token_endpoint_auth_method': 'none'})
        assert response.status_code == 400


async def test_protected_mcp_and_separate_bridge_auth(client):
    async with client() as (c, app):
        response = await c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert response.status_code == 401
        assert "oauth-protected-resource" in response.headers["www-authenticate"]
        assert (await c.post("/bridge/session", json={"status": {}})).status_code == 401
        assert (await c.post("/bridge/session", headers={"Authorization": "Bearer " + "bridge-" * 8}, json={"status": {}})).status_code == 200


async def test_oauth_pkce_consent_tools_and_single_use_code(client):
    async with client() as (c, app):
        client_id, verifier, approved = await authorization_code(c)
        assert approved.status_code == 303, approved.text
        query = parse_qs(urlsplit(approved.headers["location"]).query)
        assert query["state"] == ["state123"]
        data = {"grant_type": "authorization_code", "client_id": client_id, "code": query["code"][0], "code_verifier": verifier, "redirect_uri": "https://grok.com/callback", "resource": "http://127.0.0.1:8787/mcp"}
        response = await c.post("/token", data=data)
        assert response.status_code == 200, response.text
        token = response.json()["access_token"]
        assert (await c.post("/token", data=data)).status_code == 400
        headers = {"Authorization": "Bearer " + token, "Accept": "application/json, text/event-stream"}
        response = await c.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "integration-test", "version": "1"}}})
        assert response.status_code == 200, response.text
        headers["MCP-Protocol-Version"] = response.json()["result"]["protocolVersion"]
        tools = await c.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert tools.status_code == 200, tools.text
        assert {t["name"] for t in tools.json()["result"]["tools"]} >= {"open_terminal", "type_text", "press_shortcut", "request_operator_help"}


async def test_wrong_owner_password_cannot_authorize(client):
    async with client() as (c, app):
        _, _, approved = await authorization_code(c, "wrong")
        assert approved.status_code == 403


async def test_wrong_pkce_does_not_issue_token(client):
    async with client() as (c, app):
        client_id, _, approved = await authorization_code(c)
        code = parse_qs(urlsplit(approved.headers["location"]).query)["code"][0]
        response = await c.post("/token", data={"grant_type": "authorization_code", "client_id": client_id, "code": code, "code_verifier": "wrong" * 16, "redirect_uri": "https://grok.com/callback"})
        assert response.status_code == 400


async def test_request_body_and_host_are_bounded(client):
    async with client() as (c, app):
        assert (await c.post("/register", content=b"x" * 17000)).status_code == 413
        assert (await c.get("/health", headers={"host": "untrusted.example"})).status_code == 400


async def test_mcp_call_through_http_bridge_and_refresh_rotation(client):
    async with client() as (c, app):
        client_id, verifier, approved = await authorization_code(c)
        code = parse_qs(urlsplit(approved.headers['location']).query)['code'][0]
        tokens = (await c.post('/token', data={'grant_type': 'authorization_code', 'client_id': client_id,
            'code': code, 'code_verifier': verifier, 'redirect_uri': 'https://grok.com/callback',
            'resource': 'http://127.0.0.1:8787/mcp'})).json()
        refresh = {'grant_type': 'refresh_token', 'client_id': client_id, 'refresh_token': tokens['refresh_token']}
        rotated = await c.post('/token', data=refresh)
        assert rotated.status_code == 200, rotated.text
        assert (await c.post('/token', data=refresh)).status_code == 400
        headers = {'Authorization': 'Bearer ' + rotated.json()['access_token'],
            'Accept': 'application/json, text/event-stream', 'MCP-Protocol-Version': '2025-11-25'}
        bridge = {'Authorization': 'Bearer ' + 'bridge-' * 8}
        assert (await c.post('/bridge/session', headers=headers, json={'status': {}})).status_code == 401
        session = (await c.post('/bridge/session', headers=bridge, json={'status': {'host_name': 'Test host'}})).json()['session']
        operation_id = str(uuid.uuid4())
        rpc = {'jsonrpc': '2.0', 'id': 42, 'method': 'tools/call', 'params': {
            'name': 'open_terminal', 'arguments': {'operation_id': operation_id}}}
        call = asyncio.create_task(c.post('/mcp', headers=headers, json=rpc))
        polled = await c.post('/bridge/poll', headers=bridge, json={'session': session, 'status': {}})
        command = polled.json()['command']
        assert command['action'] == 'open_terminal'
        assert command['id'] == operation_id
        assert command['deadline_at'] > 0
        response = await c.post('/bridge/result', headers=bridge, json={'session': session, 'id': operation_id,
            'result': {'status': 'sent_unverified', 'completed': 1, 'screen_verified': True}})
        assert response.status_code == 200
        result = await asyncio.wait_for(call, 2)
        assert result.status_code == 200, result.text
        content = json.loads(result.json()['result']['content'][0]['text'])
        assert content['screen_verified'] is False
        assert content['operation_id'] == operation_id
        # A repeated MCP attempt returns the stored result without another delivery.
        duplicate = await c.post('/mcp', headers=headers, json=rpc)
        assert duplicate.json()['result'] == result.json()['result']
        assert app.state.broker.pending is None
