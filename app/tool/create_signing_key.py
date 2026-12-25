"""Create an owner-only Android release identity once. Never replace an existing key."""
import os
from pathlib import Path
import secrets
import shutil
import subprocess


def main():
    if not shutil.which('keytool'):
        raise SystemExit('Install a JDK with keytool first.')
    root = Path(__file__).resolve().parents[1] / '.signing'
    os.umask(0o077)
    root.mkdir(mode=0o700, exist_ok=True)
    os.chmod(root, 0o700)
    key, properties = root / 'release.p12', root / 'release.properties'
    if key.exists() or properties.exists():
        raise SystemExit('Signing files already exist. Keep and back up the existing identity; nothing was replaced.')
    password = secrets.token_urlsafe(36)
    env = {**os.environ, 'SYNTKEY_KEY_PASSWORD': password}
    subprocess.run(['keytool', '-genkeypair', '-keystore', str(key), '-storetype', 'PKCS12',
        '-storepass:env', 'SYNTKEY_KEY_PASSWORD', '-keypass:env', 'SYNTKEY_KEY_PASSWORD',
        '-alias', 'syntkey', '-keyalg', 'RSA', '-keysize', '4096', '-validity', '10000',
        '-dname', 'CN=SyntKey Release, O=Synthetic Construct', '-noprompt'], env=env, check=True)
    properties.write_text(f'storePassword={password}\nkeyPassword={password}\nkeyAlias=syntkey\n')
    os.chmod(key, 0o600)
    os.chmod(properties, 0o600)
    print(f'Release identity created in {root}. Back up this directory privately before publishing.')
    print('The private key and passwords were not printed. Keep them out of Git and release archives.')


if __name__ == '__main__':
    main()
