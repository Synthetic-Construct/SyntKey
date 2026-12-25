# SyntKey Installer

First supported profile: **Seeed XIAO ESP32S3 Plus, 16 MB**. The original 8 MB XIAO ESP32S3 is a different board and is deliberately rejected by this package.

## First use

1. Connect the external antenna. Hold BOOT while plugging the board into USB, then release BOOT.
2. Extract the complete installer and firmware archives. Run `SyntKeyInstaller.exe` on Windows or `SyntKeyInstaller` on Linux. Keep its `_internal` directory beside the executable.
3. Choose the board's `manifest.json`, select its USB port and confirm replacement. Click **Install firmware**.
4. Save the private pairing card. Press RESET without BOOT. Open SyntKey on the phone and pair using the displayed six-digit PIN.

Every install creates a new random PIN and replaces old Bluetooth bonds. Forget the previous pairing on the phone before pairing again. The installer writes only the listed firmware images and NVS provisioning partition, after checking SHA-256, chip type and flash size. It does not erase the whole flash. Never disconnect USB during flashing. It installs no software on the eventual USB Host.

If the port is missing, use a USB data cable and enter BOOT mode again. On Linux the current user needs permission for the serial port, typically through the distribution's `dialout` or `uucp` group or device ACL. Do not run the GUI as root. The firmware does not advertise BLE without a provisioned PIN. No universal/default PIN exists.

## Run from source

Use Python 3.12 with Tk installed (the Windows python.org installer includes Tk; Linux often packages it as `python3-tk` or `tk`). From the repository root:

```sh
python3 -m venv firmware/installer/.venv
firmware/installer/.venv/bin/python -m pip install -r firmware/installer/requirements.txt
firmware/installer/.venv/bin/python firmware/installer/install.py
```

On Windows use `firmware\installer\.venv\Scripts\python.exe` instead of the `bin/python` path. Advanced command-line provisioning is available with `--manifest PATH --port PORT --confirm-replace`; it prints the new PIN, so keep its output private.

## Build and test

```sh
firmware/installer/.venv/bin/python -m unittest discover -s firmware/installer -v
firmware/installer/.venv/bin/python -m pip install pyinstaller==6.22.3
firmware/installer/.venv/bin/python firmware/installer/build.py
```

Build Windows on Windows and Linux on Linux; PyInstaller is not a cross-compiler. Build Linux release artifacts on Ubuntu 22.04 for a conservative glibc baseline. Locally built Arch Linux executables may require newer glibc. Neither build nor unit tests flash a board. GUI and physical provisioning acceptance are separate checks.

The installer source is MIT, but its executable bundles third-party components, including **esptool 4.9.0 (GPL-2.0-or-later)**, NVS generator (Apache-2.0), PySerial (BSD) and the Python runtime. A compiled installer must be distributed with the dependency licenses and corresponding sources, including the installer source and build instructions. The release workflow collects these into the installer artifact; do not publish a naked executable without those accompanying files. PyInstaller has a bootloader exception; that does not remove other dependencies' obligations.
