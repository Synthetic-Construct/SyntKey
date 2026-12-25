"""Assemble an explicit allowlist of locally built beta artifacts, never the workspace."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def archive(path, files):
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as output:
        for source, name in sorted(files, key=lambda item: item[1]):
            output.write(source, name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apksigner', required=True, help='Android SDK apksigner executable')
    parser.add_argument('--board', default='xiao_esp32s3_plus')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-z0-9_]+', args.board): parser.error('Invalid board ID.')
    apk = ROOT / 'app/build/app/outputs/flutter-apk/app-release.apk'
    signed = subprocess.check_output([args.apksigner, 'verify', '--print-certs', str(apk)], text=True)
    if 'CN=Android Debug' in signed or 'certificate SHA-256 digest:' not in signed:
        raise SystemExit('A verified release-signed APK is required.')
    spec = importlib.util.spec_from_file_location('syntkey_installer', ROOT / 'firmware/installer/install.py')
    installer_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer_module)
    firmware = ROOT / 'firmware/dist' / args.board
    manifest = installer_module.verify_package(firmware / 'manifest.json')
    version = manifest['version']
    if not re.fullmatch(r'[a-zA-Z0-9.+-]+', version): raise SystemExit('Invalid package version.')
    installer = ROOT / 'firmware/installer/dist/SyntKeyInstaller'
    for required in ('DEPENDENCIES.json', 'sources/syntkey-installer/install.py', 'third-party/Python-LICENSE'):
        if not (installer / required).is_file():
            raise SystemExit('Complete the installer source/license collection before packaging.')
    executable = installer / ('SyntKeyInstaller.exe' if platform.system() == 'Windows' else 'SyntKeyInstaller')
    subprocess.run([str(executable), '--verify-only', '--manifest', str(firmware / 'manifest.json')], check=True)
    output = ROOT / 'artifacts/releases' / version
    output.mkdir(parents=True, exist_ok=True)
    apk_name = f'SyntKey-Master-{version}.apk'
    shutil.copyfile(apk, output / apk_name)
    firmware_name = f'SyntKey-{args.board}-{version}.zip'
    files = [(firmware / name, f'{args.board}/{name}') for name in ['manifest.json', 'SHA256SUMS'] + [f['file'] for f in manifest['files']]]
    files += [(ROOT / 'firmware/installer/README.md', f'{args.board}/README.md'), (ROOT / 'LICENSE', f'{args.board}/LICENSE')]
    archive(output / firmware_name, files)
    installer_name = f'SyntKey-Installer-{platform.system().lower()}-{platform.machine()}-local-{version}.zip'
    archive(output / installer_name, [(path, 'SyntKeyInstaller/' + path.relative_to(installer).as_posix()) for path in installer.rglob('*') if path.is_file()])
    hashes = []
    for name in (apk_name, firmware_name, installer_name):
        hashes.append(hashlib.sha256((output / name).read_bytes()).hexdigest() + '  ' + name)
    (output / 'SHA256SUMS').write_text('\n'.join(hashes) + '\n')
    (output / 'SIGNING-CERTIFICATE.txt').write_text(signed)
    (output / 'README.txt').write_text('''SyntKey beta: local acceptance package

1. Extract the complete installer and board archives. Run SyntKeyInstaller,
   choose the board manifest.json and install. Save your private Bluetooth PIN.
2. Press RESET without BOOT, install the Android APK and pair using the PIN.
   Earlier debug-signed APKs must be uninstalled first; save setup before doing so.
3. Configure the Grok bridge using a hosted invitation or advanced self-hosting.
   Scan the pairing QR or enter the service address supplied with your invitation.

This local installer build targets the builder's OS/glibc. Prefer the corresponding
CI Windows/Linux artifact for distribution after testing. No physical hardware
test, production deployment or GitHub publication is implied by these archives.
The host must use an English (US) physical keyboard layout. No terminal output
or screen capture is available. Verify behavior and use Stop when finished.
Keep the complete installer directory, sources and third-party notices together.
''')
    print(f'Local beta package: {output}')


if __name__ == '__main__':
    main()
