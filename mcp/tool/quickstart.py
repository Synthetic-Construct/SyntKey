"""Temporary HTTPS relay for operator testing; Ctrl+C stops both processes."""

import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    os.umask(0o077)
    # Fail before exposing a port belonging to a different process.
    with socket.socket() as check:
        try:
            check.bind(('127.0.0.1', 8787))
        except OSError:
            raise SystemExit('Port 8787 is already in use. Stop the previous relay first (Ctrl+C in its terminal). Nothing was started.') from None
    tunnel = ROOT / '.tools/cloudflared'
    python = ROOT / '.venv/bin/python'
    if not tunnel.is_file() or not python.is_file():
        raise SystemExit('Run bash mcp/tool/setup.sh --tunnel first.')
    logs = ROOT / 'logs'
    logs.mkdir(exist_ok=True, mode=0o700)
    children = []

    def interrupted(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupted)
    try:
        with (logs / 'tunnel.log').open('w') as log:
            children.append(subprocess.Popen([str(tunnel), 'tunnel', '--no-autoupdate', '--protocol', 'http2',
                '--url', 'http://127.0.0.1:8787'], stdout=log, stderr=log))
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if children[0].poll() is not None:
                    raise RuntimeError(f'Tunnel failed. See {logs / "tunnel.log"}')
                match = re.search(r'https://[a-z0-9-]+\.trycloudflare\.com', (logs / 'tunnel.log').read_text())
                if match:
                    break
                time.sleep(0.25)
            else:
                raise RuntimeError('No public tunnel URL within 60 seconds.')
            url = match.group(0)
            env = {**os.environ, 'PYTHONPATH': str(ROOT / 'src')}
            children.append(subprocess.Popen([str(python), '-m', 'syntkey_mcp.server', '--public-url', url], env=env))
            print(f'Grok custom connector URL: {url}/mcp', flush=True)
            print('Keep this process running. The URL changes on restart. Ctrl+C stops the relay.', flush=True)
            while all(child.poll() is None for child in children):
                time.sleep(1)
            raise RuntimeError('A relay process stopped. Inspect the host before starting another session.')
    except KeyboardInterrupt:
        print('Stopping the temporary relay. Pending commands will not be replayed.', flush=True)
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == '__main__':
    main()
