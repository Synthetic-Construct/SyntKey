# Contributing

Keep project-authored code, UI, documentation and tests in English. Firmware uses native ESP-IDF 5.5, NimBLE and TinyUSB; do not introduce Arduino or PlatformIO. Flutter/Dart app files and caches belong under `app/`, service files under `mcp/`, board profiles and installer under `firmware/`.

Before changing a wire operation, update `docs/protocol.md`, both clients and contract tests together. Preserve single-flight command execution, bounded deadlines, explicit authorization and no replay after uncertain results. A USB acknowledgement is not proof of screen contents or command execution.

New boards need a separate `firmware/boards/<id>/` profile with chip, native USB wiring, flash size, partition layout, antenna requirements and installation steps. Do not copy the Plus profile onto an 8 MB board. Build the profile, test installation and authenticated pairing on real hardware, and record results before calling it supported.

Run the checks relevant to the change:

```sh
.venv/bin/python -m unittest discover -s tests -v
PYTHONPATH=mcp/src mcp/.venv/bin/python -m pytest mcp/tests -q
firmware/installer/.venv/bin/python -m unittest discover -s firmware/installer -v
bash app/tool/flutter.sh analyze
bash app/tool/flutter.sh test test tool/preview_test.dart
source scripts/activate-idf.sh
python3 scripts/package_firmware.py --board xiao_esp32s3_plus
```

Report hardware, OS, firmware/app versions, expected/observed behavior and redacted diagnostics in bug reports. Never include pairing PINs, bridge keys, OAuth tokens, account passwords, signing keys, `.state/` or private configuration. Security issues follow `SECURITY.md`. Pull requests should explain the concrete behavior change and relevant verification; mark physical testing honestly. Do not publish APKs signed with the project's private identity from untrusted pull requests.
