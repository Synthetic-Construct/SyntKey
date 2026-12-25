"""Provisioning contract tests: no serial port is opened."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from install import install, verify_package


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.manifest = self.root / 'manifest.json'
        entries = []
        for name, offset in [('bootloader.bin', '0x0'), ('partitions.bin', '0x8000'), ('syntkey.bin', '0x10000')]:
            content = name.encode()
            (self.root / name).write_bytes(content)
            entries.append(dict(file=name, offset=offset, sha256=hashlib.sha256(content).hexdigest()))
        self.manifest.write_text(json.dumps(dict(chip='esp32s3', flash_size='16MB', name='Test board', version='test',
            nvs_offset='0x9000', nvs_size='0x6000', pairing='unique-passkey-secure-connections', files=entries)))

    def test_tampering_is_rejected_before_hardware_access(self):
        (self.root / 'syntkey.bin').write_bytes(b'changed')
        with patch('esptool.main') as flash:
            with self.assertRaisesRegex(ValueError, 'checksum'):
                install(self.manifest, 'TEST')
            flash.assert_not_called()

    def test_wrong_flash_size_never_writes(self):
        with patch('esptool.main', side_effect=lambda args: print('Detected flash size: 8MB')) as flash:
            with self.assertRaisesRegex(ValueError, '16MB'):
                install(self.manifest, 'TEST')
            self.assertEqual(flash.call_count, 1)

    def test_real_nvs_generation_and_private_temporary_cleanup(self):
        files = []
        def fake_esptool(args):
            if 'flash_id' in args:
                print('Detected flash size: 16MB')
            else:
                self.assertIn('write_flash', args)
                binary = Path(args[args.index('0x9000') + 1])
                self.assertEqual(binary.stat().st_size, 0x6000)
                csv = binary.parent / 'settings.csv'
                self.assertIn('passkey,data,u32,123456', csv.read_text())
                self.assertIn(b'passkey', binary.read_bytes())
                files.append(binary)
        with patch('esptool.main', side_effect=fake_esptool), patch('secrets.randbelow', return_value=23456):
            self.assertEqual(install(self.manifest, 'TEST')['pin'], '123456')
        self.assertEqual(len(files), 1)
        self.assertFalse(files[0].exists())

    def test_invalid_layout_is_rejected(self):
        data = json.loads(self.manifest.read_text())
        data['files'][0]['offset'] = '0x9000'
        self.manifest.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            verify_package(self.manifest)


if __name__ == '__main__':
    unittest.main()
