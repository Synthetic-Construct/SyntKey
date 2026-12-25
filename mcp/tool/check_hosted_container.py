"""Isolated container + Chromium OAuth smoke test. Never sends a HID action.

Build the Compose image first. Uses only loopback, disposable tmpfs state and a
temporary browser profile; stops/removes the container on success or failure.
"""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def main():
    os.umask(0o077)
    with socket.socket() as check:
        check.bind(('127.0.0.1', 18787))
    image = command('docker', 'compose', '-f', str(ROOT / 'mcp/deploy/compose.yaml'), 'images', '-q', 'connect')
    if not image:
        image = 'deploy-connect'
    name = 'syntkey-smoke-' + secrets.token_hex(4)
    origin = 'http://127.0.0.1:18787'
    command('docker', 'run', '--detach', '--rm', '--name', name, '--read-only',
        '--tmpfs', '/tmp:size=64m,mode=1777', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
        '--publish', '127.0.0.1:18787:8787', image, '--hosted', '--host', '0.0.0.0',
        '--state-dir', '/tmp/state', '--public-url', origin)
    try:
        deadline = time.monotonic() + 25
        while True:
            try:
                with urlopen(origin, timeout=1) as response:
                    assert b'Sign in to SyntKey' in response.read()
                break
            except (URLError, OSError):
                if time.monotonic() >= deadline:
                    raise RuntimeError('Hosted container did not become ready.') from None
                time.sleep(.25)
        # A disposable account; no real user credentials enter this check.
        setup = command('docker', 'exec', name, 'python', '-c', '''
import json
from pathlib import Path
from syntkey_mcp.accounts import Accounts
root = Path('/tmp/state')
config = json.loads((root / 'config.json').read_text())
accounts = Accounts(root / 'accounts.sqlite')
accounts.join(accounts.invite(), 'browser-test', config['owner_password'])
accounts.close()
config['browser_username'] = 'browser-test'
print(json.dumps(config))
''')
        with tempfile.TemporaryDirectory(prefix='syntkey-hosted-check-') as directory:
            path = Path(directory) / 'config.json'
            path.write_text(setup)
            subprocess.run(['node', str(ROOT / 'mcp/tool/check_browser_auth.mjs'), str(path)], check=True)
        print('PASS: non-root read-only container, hosted portal and real Chromium account OAuth. No hardware commands.')
    finally:
        subprocess.run(['docker', 'stop', '--time', '5', name], stdout=subprocess.DEVNULL, check=True)


if __name__ == '__main__':
    main()
