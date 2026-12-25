/** Test the actual consent form and cross-origin redirect in headless Chromium.
 * The callback is intercepted locally: no authorization code leaves the browser.
 * Requires Node 22+ and Chromium; does not request any HID action.
 */
import assert from 'node:assert/strict';
import {readFileSync, mkdtempSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {spawn} from 'node:child_process';
import {randomBytes, createHash} from 'node:crypto';
import {setTimeout as delay} from 'node:timers/promises';

const config = JSON.parse(readFileSync(process.argv[2] || new URL('../.state/config.json', import.meta.url), 'utf8'));
const origin = config.public_url;
const callback = 'https://syntkey-browser-check.invalid/callback';
const state = randomBytes(24).toString('base64url');
const verifier = randomBytes(48).toString('base64url');
const request = (path, options = {}) => fetch(origin + path, {
  ...options, redirect: 'manual', signal: AbortSignal.timeout(15000),
});
const registration = await request('/register', {method: 'POST', headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({client_name: 'SyntKey browser regression check', redirect_uris: [callback],
    token_endpoint_auth_method: 'none', grant_types: ['authorization_code', 'refresh_token'], response_types: ['code']})});
assert.equal(registration.status, 201, 'Client registration failed');
const {client_id} = await registration.json();
const query = new URLSearchParams({client_id, response_type: 'code', redirect_uri: callback,
  scope: 'syntkey:control', state, code_challenge: createHash('sha256').update(verifier).digest('base64url'),
  code_challenge_method: 'S256', resource: origin + '/mcp'});
const authorize = await request('/authorize?' + query);
assert.ok([302, 307].includes(authorize.status), 'Authorization did not redirect');
const approval = authorize.headers.get('location');
assert.equal(new URL(approval).origin, origin, 'Unexpected password form origin');

const profile = mkdtempSync(join(tmpdir(), 'syntkey-browser-check-'));
const browser = spawn(process.env.CHROMIUM || '/usr/bin/chromium', ['--headless', '--disable-gpu',
  '--no-first-run', '--no-default-browser-check', '--disable-background-networking',
  '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1', '--user-data-dir=' + profile,
  'about:blank'], {stdio: ['ignore', 'ignore', 'pipe']});
let ws, tokens, browserError;
const deadline = Date.now() + 45000;
const watchdog = setTimeout(() => browser.kill(), 45000);
try {
  const debug = await new Promise((resolve, reject) => {
    let output = '';
    browser.stderr.on('data', data => {
      output += data;
      const match = output.match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (match) resolve(match[1]);
    });
    browser.on('error', () => reject(Error('Cannot launch Chromium')));
    browser.on('exit', () => reject(Error('Chromium exited before debugging was available')));
  });
  ws = new WebSocket(debug);
  await new Promise((resolve, reject) => {ws.onopen = resolve; ws.onerror = reject;});
  let id = 0, cspBlocked = false, callbackUrl;
  const pending = new Map();
  const send = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
    const current = ++id;
    const timer = setTimeout(() => {pending.delete(current); reject(Error('Browser command timed out'));}, 10000);
    pending.set(current, {resolve: value => {clearTimeout(timer); resolve(value);},
      reject: error => {clearTimeout(timer); reject(error);}});
    ws.send(JSON.stringify({id: current, method, params, ...(sessionId ? {sessionId} : {})}));
  });
  ws.onmessage = async ({data}) => {
    try {
      const message = JSON.parse(data);
      if (message.id) {
        const handler = pending.get(message.id);
        pending.delete(message.id);
        if (handler) message.error ? handler.reject(Error('Browser command failed')) : handler.resolve(message.result);
      }
      if (message.method === 'Log.entryAdded' && /form-action|Content Security Policy/i.test(message.params.entry.text)) {
        cspBlocked = true;
      }
      if (message.method === 'Fetch.requestPaused') {
        const target = new URL(message.params.request.url);
        assert.equal(target.origin + target.pathname, callback, 'Unexpected intercepted callback');
        await send('Fetch.fulfillRequest', {requestId: message.params.requestId, responseCode: 200,
          responseHeaders: [{name: 'Content-Type', value: 'text/html'}, {name: 'Cache-Control', value: 'no-store'}],
          body: Buffer.from('<!doctype html><title>SyntKey test</title>Callback received.').toString('base64'),
        }, message.sessionId);
        callbackUrl = target;
      }
    } catch {browserError = Error('Browser event check failed');}
  };
  const {targetId} = await send('Target.createTarget', {url: 'about:blank'});
  const {sessionId} = await send('Target.attachToTarget', {targetId, flatten: true});
  const call = (method, params = {}) => send(method, params, sessionId);
  await call('Page.enable');
  await call('Runtime.enable');
  await call('Log.enable');
  await call('Fetch.enable', {patterns: [{urlPattern: callback + '*', requestStage: 'Request'}]});
  await call('Page.navigate', {url: approval});
  let ready = false;
  while (Date.now() < deadline) {
    const result = await call('Runtime.evaluate', {
      expression: 'Boolean(document.querySelector("input[name=password]"))', returnByValue: true});
    if (result.result.value) {ready = true; break;}
    await delay(100);
  }
  assert.ok(ready, 'Consent form did not load');
  if (config.browser_username) {
    await call('Runtime.evaluate', {expression:
      `document.querySelector('input[name=username]').value=${JSON.stringify(config.browser_username)};`});
  }
  await call('Runtime.evaluate', {expression:
    `document.querySelector('input[name=password]').value=${JSON.stringify(config.owner_password)}; document.querySelector('form').requestSubmit();`});
  while (!callbackUrl && !cspBlocked && !browserError && Date.now() < deadline) await delay(100);
  assert.ok(!cspBlocked, 'Content Security Policy blocked the consent redirect');
  if (browserError) throw browserError;
  assert.ok(callbackUrl, 'Browser did not reach the OAuth callback');
  assert.ok(callbackUrl.searchParams.get('state') === state, 'OAuth state mismatch');
  assert.ok(callbackUrl.searchParams.get('code'), 'No authorization code returned');
  const exchange = await request('/token', {method: 'POST', body: new URLSearchParams({
    grant_type: 'authorization_code', client_id, code: callbackUrl.searchParams.get('code'),
    code_verifier: verifier, redirect_uri: callback, resource: origin + '/mcp',
  })});
  assert.equal(exchange.status, 200, 'Browser-issued code exchange failed');
  tokens = await exchange.json();
  assert.ok(tokens.access_token && tokens.refresh_token, 'Token response incomplete');
  console.log('PASS: Chromium form submission, cross-origin callback, OAuth state and PKCE token exchange.');
  console.log('No real Grok session or HID action was used.');
} finally {
  clearTimeout(watchdog);
  ws?.close();
  browser.kill();
  for (let i = 0; i < 50 && browser.exitCode === null && browser.signalCode === null; i++) await delay(100);
  if (browser.exitCode === null && browser.signalCode === null) browser.kill('SIGKILL');
  else rmSync(profile, {recursive: true, force: true});
  if (tokens) {
    for (const name of ['access_token', 'refresh_token']) {
      await request('/revoke', {method: 'POST', body: new URLSearchParams({client_id, token: tokens[name], token_type_hint: name})});
    }
  }
}
