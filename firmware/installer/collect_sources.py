"""Collect dependency notices and exact-version source archives beside an installer.

Run in the same isolated environment used to build it. Downloaded archives are
never extracted or executed. PyPI archives are checked against published SHA-256.
"""
import hashlib
from importlib.metadata import distributions
import json
from pathlib import Path
import shutil
import sys
import tkinter
from urllib.parse import quote
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent


def download(url):
    if not url.startswith('https://'):
        raise ValueError('Dependency downloads must use HTTPS.')
    with urlopen(url, timeout=60) as response:
        return response.read()


def main():
    output = ROOT / 'dist/SyntKeyInstaller'
    sources = output / 'sources'
    sources.mkdir(parents=True, exist_ok=True)
    notices = output / 'third-party'
    notices.mkdir(exist_ok=True)
    cache = ROOT / '.cache/pypi'
    cache.mkdir(parents=True, exist_ok=True)
    inventory = []
    for package in sorted(distributions(), key=lambda p: p.metadata['Name'].lower()):
        name, version = package.metadata['Name'], package.version
        destination = notices / f'{name}-{version}'
        destination.mkdir(exist_ok=True)
        for filename in package.files or []:
            if any(word in str(filename).lower() for word in ('license', 'copying', 'notice')):
                original = Path(package.locate_file(filename))
                if original.is_file():
                    relative = Path(str(filename))
                    # Preserve notice basenames without allowing traversal from package metadata.
                    target = destination / str(relative).replace('/', '_').replace('\\', '_')
                    shutil.copyfile(original, target)
        record = cache / f'{name}-{version}.json'
        if not record.exists():
            record.write_bytes(download(f'https://pypi.org/pypi/{quote(name)}/{quote(version)}/json'))
        metadata = json.loads(record.read_text())
        sdists = [entry for entry in metadata['urls'] if entry['packagetype'] == 'sdist']
        if not sdists:
            raise RuntimeError(f'No source distribution for {name} {version}; review before release.')
        entry = sdists[0]
        filename = Path(entry['filename']).name
        target = sources / filename
        content = target.read_bytes() if target.exists() else download(entry['url'])
        checksum = hashlib.sha256(content).hexdigest()
        if checksum != entry['digests']['sha256']:
            raise RuntimeError(f'Source checksum mismatch for {name}.')
        target.write_bytes(content)
        inventory.append({'name': name, 'version': version, 'source': entry['url'], 'sha256': checksum,
                          'license': metadata['info'].get('license_expression') or metadata['info'].get('license')})
        print(f'Collected {name} {version}')
    own = sources / 'syntkey-installer'
    own.mkdir(exist_ok=True)
    for name in ('install.py', 'build.py', 'collect_sources.py', 'requirements.txt', 'README.md'):
        shutil.copyfile(ROOT / name, own / name)
    shutil.copyfile(ROOT.parents[1] / 'LICENSE', own / 'LICENSE')
    # CPython, Tcl and Tk include permissive license notices; ship those too.
    python_version = '.'.join(map(str, sys.version_info[:3]))
    tcl_branch = str(tkinter.TclVersion).replace('.', '-')
    tk_branch = str(tkinter.TkVersion).replace('.', '-')
    for name, url in {
        'Python-LICENSE': f'https://raw.githubusercontent.com/python/cpython/v{python_version}/LICENSE',
        'Tcl-license.terms': f'https://raw.githubusercontent.com/tcltk/tcl/core-{tcl_branch}-branch/license.terms',
        'Tk-license.terms': f'https://raw.githubusercontent.com/tcltk/tk/core-{tk_branch}-branch/license.terms',
    }.items():
        if not (notices / name).exists():
            (notices / name).write_bytes(download(url))
    (output / 'DEPENDENCIES.json').write_text(json.dumps(inventory, indent=2) + '\n')
    (output / 'README.txt').write_text('SyntKey Installer\n\nSee sources/syntkey-installer/README.md for usage, builds and licenses.\nKeep this complete directory together when distributing it.\n')


if __name__ == '__main__':
    main()
