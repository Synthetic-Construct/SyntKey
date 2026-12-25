"""Build on the target OS; bundle firmware separately using its verified manifest."""
import os
from pathlib import Path
import subprocess
import sys
import shutil

ROOT = Path(__file__).resolve().parent


def main():
    import tkinter  # Fail before a GUI-less executable is produced.
    command = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir',
        '--name', 'SyntKeyInstaller', '--distpath', str(ROOT / 'dist'),
        '--workpath', str(ROOT / 'build'), '--specpath', str(ROOT / 'build'),
        '--collect-all', 'esptool', '--collect-all', 'esp_idf_nvs_partition_gen',
        '--collect-submodules', 'serial.tools']
    # Standalone Python distributions can keep Tcl/Tk outside ldconfig's paths.
    # Include those shared libraries explicitly; PyInstaller then follows their dependencies.
    if sys.platform == 'linux':
        for pattern in ('libtcl*.so*', 'libtk*.so*'):
            for library in (Path(sys.base_prefix) / 'lib').glob(pattern):
                command += ['--add-binary', f'{library}:.']
    # Preserve downloaded source archives/notices between local rebuilds.
    cache = ROOT / '.cache/notices'
    output = ROOT / 'dist/SyntKeyInstaller'
    for name in ('sources', 'third-party'):
        if (output / name).exists(): shutil.copytree(output / name, cache / name, dirs_exist_ok=True)
    if os.name == 'nt': command.append('--windowed')
    subprocess.run(command + [str(ROOT / 'install.py')], check=True)
    if sys.platform == 'linux':
        # Some python-build-standalone runtimes incorrectly request an executable
        # stack; glibc >= 2.41 refuses to load them. Change only the bundled copy.
        patcher = Path(sys.executable).parent / 'patchelf'
        if not patcher.exists():
            patcher = shutil.which('patchelf')
        for library in (ROOT / 'dist/SyntKeyInstaller/_internal').glob('libpython*.so*'):
            if patcher:
                subprocess.run([str(patcher), '--clear-execstack', str(library)], check=True)
    executable = ROOT / 'dist/SyntKeyInstaller' / ('SyntKeyInstaller.exe' if os.name == 'nt' else 'SyntKeyInstaller')
    subprocess.run([str(executable), '--help'], check=True)
    for name in ('sources', 'third-party'):
        if (cache / name).exists(): shutil.copytree(cache / name, output / name, dirs_exist_ok=True)
    print('Installer built in firmware/installer/dist. Include dependency licenses and sources before distribution; see README.md.')


if __name__ == '__main__':
    main()
