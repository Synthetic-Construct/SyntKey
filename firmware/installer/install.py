"""SyntKey firmware installer. Uses native ESP-IDF artifacts; no SDK needed."""

import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import tempfile


def verify_package(manifest_path):
    manifest_path = Path(manifest_path).resolve()
    data = json.loads(manifest_path.read_text())
    if data.get('chip') != 'esp32s3' or data.get('pairing') != 'unique-passkey-secure-connections':
        raise ValueError('Choose a supported secure ESP32-S3 firmware package.')
    if data.get('nvs_offset') != '0x9000' or data.get('nvs_size') != '0x6000':
        raise ValueError('Unsupported provisioning partition layout.')
    expected = {'bootloader.bin': '0x0', 'partitions.bin': '0x8000', 'syntkey.bin': '0x10000'}
    files = data.get('files', [])
    if len(files) != 3 or {f['file']: f['offset'] for f in files} != expected:
        raise ValueError('Firmware package is incomplete.')
    for item in files:
        path = (manifest_path.parent / item['file']).resolve()
        if path.parent != manifest_path.parent or hashlib.sha256(path.read_bytes()).hexdigest() != item['sha256']:
            raise ValueError('Firmware checksum failed. Download the release package again.')
    return data


def install(manifest_path, port, notify=print):
    import esptool
    from esp_idf_nvs_partition_gen import nvs_partition_gen
    manifest_path = Path(manifest_path).resolve()
    data = verify_package(manifest_path)
    notify('Checking board and flash size…')
    captured = io.StringIO()
    with contextlib.redirect_stdout(captured):
        esptool.main(['--chip', 'esp32s3', '--port', port, 'flash_id'])
    detected = re.search(r'Detected flash size:\s*(\d+\s*MB)', captured.getvalue())
    if not detected or detected.group(1).replace(' ', '') != data['flash_size']:
        raise ValueError(f'This package requires {data["flash_size"]} flash. Choose the correct board profile.')
    pin = secrets.randbelow(900000) + 100000
    # Private temporary provisioning data is deleted after flashing.
    with tempfile.TemporaryDirectory(prefix='syntkey-provision-') as directory:
        root = Path(directory)
        source, binary = root / 'settings.csv', root / 'nvs.bin'
        source.write_text(f'key,type,encoding,value\nsyntkey,namespace,,\npasskey,data,u32,{pin}\n')
        args = argparse.Namespace(input=str(source), output=str(binary), size=data['nvs_size'], version=2, outdir=str(root))
        with contextlib.redirect_stdout(io.StringIO()):
            try: nvs_partition_gen.generate(args)
            except SystemExit as error: raise ValueError('Could not generate the board pairing setup.') from error
        if not binary.exists() or binary.stat().st_size != int(data['nvs_size'], 0):
            raise ValueError('Generated pairing setup is incomplete. Nothing was flashed.')
        command = ['--chip', 'esp32s3', '--port', port, '--baud', '460800', '--after', 'hard_reset',
            'write_flash', '--flash_mode', 'dio', '--flash_size', data['flash_size'], '--flash_freq', '80m']
        for item in data['files']:
            command += [item['offset'], str(manifest_path.parent / item['file'])]
        command += [data['nvs_offset'], str(binary)]
        notify('Installing firmware and unique Bluetooth pairing setup…')
        with contextlib.redirect_stdout(io.StringIO()):
            esptool.main(command)
    return {'pin': f'{pin:06d}', 'board': data['name'], 'version': data['version']}


def gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    import threading
    import queue
    from serial.tools.list_ports import comports
    window = tk.Tk()
    window.title('SyntKey Installer')
    window.geometry('640x520')
    frame = ttk.Frame(window, padding=24)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='Set up your SyntKey', font=('', 20, 'bold')).pack(anchor='w')
    ttk.Label(frame, text='1. Connect the antenna. Hold BOOT while plugging in USB, then release BOOT.', wraplength=570).pack(anchor='w', pady=12)
    manifest = tk.StringVar()
    def choose():
        filename = filedialog.askopenfilename(title='Choose firmware manifest', filetypes=[('SyntKey firmware', 'manifest.json')])
        if filename:
            try:
                data = verify_package(filename)
                manifest.set(filename)
                board.set(data['name'] + ' — ' + data['version'])
            except Exception as error: messagebox.showerror('Invalid package', str(error))
    ttk.Button(frame, text='2. Choose firmware package', command=choose).pack(anchor='w')
    board = tk.StringVar(value='Select manifest.json from your downloaded firmware folder.')
    ttk.Label(frame, textvariable=board, wraplength=570).pack(anchor='w', pady=8)
    port = ttk.Combobox(frame, state='readonly', width=40)
    port.pack(anchor='w')
    def refresh():
        port['values'] = [p.device for p in comports() if p.vid == 0x303a]
        if len(port['values']) == 1: port.current(0)
    ttk.Button(frame, text='Refresh USB devices', command=refresh).pack(anchor='w', pady=8)
    consent = tk.BooleanVar()
    ttk.Checkbutton(frame, variable=consent, text='This is my board. Replace its firmware and Bluetooth pairing.').pack(anchor='w', pady=8)
    status = tk.StringVar(value='3. Select your USB port, then install.')
    ttk.Label(frame, textvariable=status, wraplength=570).pack(anchor='w', pady=12)
    events = queue.Queue()
    running = False
    installed = None
    def save_pin():
        if installed is None:
            return
        filename = filedialog.asksaveasfilename(title='Save your private pairing card',
            initialfile='syntkey-pairing.txt', defaultextension='.txt', filetypes=[('Text file', '*.txt')])
        if filename:
            fd = os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w') as destination:
                destination.write(f'SyntKey private pairing card\nBoard: {installed["board"]}\nFirmware: {installed["version"]}\nBluetooth PIN: {installed["pin"]}\nKeep this card private. Reinstalling firmware generates a new PIN.\n')
            if os.name == 'posix': os.chmod(filename, 0o600)
    def start():
        nonlocal running
        if running or not manifest.get() or not port.get() or not consent.get():
            messagebox.showinfo('Complete setup', 'Choose firmware, select the board and confirm replacement first.')
            return
        running = True
        button.configure(state='disabled')
        path, serial_port = manifest.get(), port.get()
        def worker():
            try: events.put(('done', install(path, serial_port, lambda value: events.put(('status', value)))))
            except Exception as error: events.put(('error', str(error)))
        threading.Thread(target=worker, daemon=True).start()
    button = ttk.Button(frame, text='Install firmware', command=start)
    button.pack(anchor='w')
    save_button = ttk.Button(frame, text='Save private pairing card', command=save_pin, state='disabled')
    save_button.pack(anchor='w', pady=8)
    def poll():
        nonlocal running, installed
        while not events.empty():
            kind, value = events.get()
            if kind == 'status': status.set(value)
            else:
                running = False
                button.configure(state='normal')
                if kind == 'done':
                    installed = value
                    save_button.configure(state='normal')
                    status.set('Installed. Press RESET without BOOT. Save this pairing PIN: ' + value['pin'])
                    messagebox.showinfo('Board ready', 'Bluetooth pairing PIN: ' + value['pin'] + '\n\nSave this PIN. Press RESET without BOOT, then add SyntKey in the phone app. If previously paired, forget the old Bluetooth pairing first.')
                else:
                    status.set('Installation stopped. Check the USB cable and download mode, then retry.')
                    messagebox.showerror('Installation failed', value)
        window.after(100, poll)
    def close():
        if running: messagebox.showinfo('Installation in progress', 'Wait for flashing to finish before closing the installer.')
        else: window.destroy()
    window.protocol('WM_DELETE_WINDOW', close)
    refresh()
    poll()
    window.mainloop()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--port')
    parser.add_argument('--confirm-replace', action='store_true')
    parser.add_argument('--verify-only', action='store_true', help='Check package and installer dependencies without opening USB')
    args = parser.parse_args()
    if args.verify_only:
        if not args.manifest: parser.error('--verify-only requires --manifest')
        import esptool
        from esp_idf_nvs_partition_gen import nvs_partition_gen
        import tkinter
        verify_package(args.manifest)
        print('Package and installer dependencies verified. No USB device was opened.')
    elif args.manifest and args.port:
        if not args.confirm_replace: parser.error('Pass --confirm-replace to replace this board firmware and pairing.')
        result = install(args.manifest, args.port)
        print('Installed. Bluetooth pairing PIN:', result['pin'])
        print('Save this PIN privately. Press RESET without BOOT to start.')
    else:
        gui()
