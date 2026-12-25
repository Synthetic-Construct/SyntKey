"""Build a native ESP-IDF board profile and package verified installer inputs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--board', choices=[p.name for p in (ROOT / 'firmware/boards').iterdir() if (p / 'board.json').exists()], required=True)
    parser.add_argument('--version', default='0.4.0-beta.1')
    args = parser.parse_args()
    if not os.environ.get('IDF_PATH'):
        raise SystemExit('Activate ESP-IDF first: source scripts/activate-idf.sh')
    profile = ROOT / 'firmware/boards' / args.board
    board = json.loads((profile / 'board.json').read_text())
    build = ROOT / 'build' / args.board
    build.mkdir(parents=True, exist_ok=True)
    subprocess.run(['idf.py', '-B', str(build), '-D', f'SDKCONFIG={build / "sdkconfig"}', '-D',
        f'SDKCONFIG_DEFAULTS={ROOT / "sdkconfig.defaults"};{profile / "sdkconfig.defaults"}', 'build'], cwd=ROOT, check=True)
    config = (build / 'sdkconfig').read_text()
    required = ['CONFIG_BT_NIMBLE_SECURITY_ENABLE=y', 'CONFIG_BT_NIMBLE_SM_SC_ONLY=1',
        f'CONFIG_ESPTOOLPY_FLASHSIZE="{board["flash_size"]}"']
    if any(value not in config for value in required):
        raise SystemExit('Build configuration does not match the secure board profile. Check sdkconfig before packaging.')
    output = ROOT / 'firmware/dist' / args.board
    output.mkdir(parents=True, exist_ok=True)
    entries = []
    for source, name, offset in [('bootloader/bootloader.bin', 'bootloader.bin', '0x0'),
        ('partition_table/partition-table.bin', 'partitions.bin', '0x8000'), ('syntkey.bin', 'syntkey.bin', '0x10000')]:
        shutil.copyfile(build / source, output / name)
        entries.append({'file': name, 'offset': offset, 'sha256': hashlib.sha256((output / name).read_bytes()).hexdigest()})
    manifest = {**board, 'version': args.version, 'protocol': 3, 'files': entries,
        'pairing': 'unique-passkey-secure-connections'}
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    (output / 'SHA256SUMS').write_text(''.join(f'{item["sha256"]}  {item["file"]}\n' for item in entries))
    print(f'Firmware package: {output}')


if __name__ == '__main__':
    main()
