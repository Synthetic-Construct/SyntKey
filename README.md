# SyntKey

**Open-source beta in preparation.** Use Grok to control a computer through a real USB keyboard, with a phone as the Master. No SyntKey software is installed on the USB Host. This release adds authenticated BLE pairing, an installer, saved app setup and optional hosted accounts. New hardware flows and the public deployment still require acceptance testing.

## Simple setup

1. **Prepare the board once.** Use a XIAO ESP32S3 Plus with its external antenna and a USB data cable. Run the [installer](firmware/installer/README.md), choose the matching firmware package and save its private six-digit pairing PIN. Plug the board into the computer you want to control.
2. **Prepare the phone once.** Install SyntKey Master, link your account in the Grok tab using the portal's code/QR, select your host profile, then connect to SyntKey over BLE and enter the board PIN. Setup is saved; authorization is never resumed automatically.
3. **Start a supervised session.** Add the service's `/mcp` URL as a custom connector in Grok and authorize it with your SyntKey account. In SyntKey, prepare the host and Start the Grok bridge. Ask Grok to enable control and perform a small test. Stop from the app or Android notification when finished.

Use the HTTPS address in your invitation or scan the pairing QR from your account. The app has no default service address. A hosted account works without running MCP yourself. Operators can use the [VPS deployment package](mcp/deploy/README.md); advanced users can [self-host](mcp/README.md).

| Component | Beta support |
| --- | --- |
| Board | Seeed XIAO ESP32S3 Plus, 16 MB; other boards need their own validated profile |
| Master app | Android APK; Linux developer build |
| USB Host | Linux; Windows profile sends Win+R → `cmd` → Enter, pending physical acceptance |
| Input | US keyboard mapping, printable ASCII including spaces and punctuation; keys and shortcuts |
| Feedback | BLE/USB/control status and confirmed USB input cycles; no screen or terminal-output access |

Read [release notes and upgrade instructions](docs/releasing.md) before replacing an older prototype installation. A phone used as USB Host needs USB OTG and a suitable physical keyboard layout. See [board profiles](firmware/boards/README.md), [contribution guidance](CONTRIBUTING.md) and [security reporting](SECURITY.md).

The primary test setup uses a phone to control a computer.

**Android phone (Master app) → BLE → XIAO ESP32S3 Plus → USB HID → Computer (Host).**

Roles can be reversed by moving the USB connection to the phone and running a Master client on the laptop. Both directions still require physical testing.

## Repository layout

| Location | Responsibility |
| --- | --- |
| [`app/`](app/README.md) | Self-contained Dart/Flutter Master app: Android, Linux, tests, tooling and build outputs |
| `firmware/` | Native ESP-IDF C++ firmware: BLE server, USB keyboard and command controller |
| `bridge/` | Python diagnostic/reference client |
| [`mcp/`](mcp/README.md) | Grok custom connector, authenticated relay, tests and local server tooling |
| `tests/` | Python and native C++ tests |
| [`docs/protocol.md`](docs/protocol.md) | Shared BLE wire contract |
| `scripts/` | ESP-IDF setup and activation |
| [`specs.md`](specs.md), [`tests_plan.md`](tests_plan.md) | Requirements and acceptance tests |

The root CMake configuration, `sdkconfig.defaults`, partition table and component lock belong to the ESP-IDF project. Flutter configuration and dependencies stay inside `app/`. Generated SDKs and build outputs are ignored by Git. All project-authored text is English.

## Current implementation

- Native **ESP-IDF 5.5**, C++, NimBLE and TinyUSB; built with `idf.py`, without Arduino or PlatformIO.
- Flutter app with BLE discovery, connection status, operator preparation, manual text/keys, Hello Traveler verification and activity logs.
- Python CLI and reusable library using the same protocol.
- Printable ASCII, up to 1024 characters per task; separate Enter, Tab, Escape, Backspace and arrow keys.
- No automatic replay after uncertain results. Output acknowledgement is distinct from operator verification.

Grok integration is implemented through a custom MCP connector and the app’s Grok bridge mode. The new hosted account flow, secure BLE provisioning and Windows terminal sequence still need physical acceptance. Screen reading, touch and mouse control are not implemented. See [the app README](app/README.md) for builds and testing.

## Build and flash firmware

Run from this directory. Requirements include Git, Python, CMake, Ninja and the system prerequisites for ESP-IDF. The setup script installs the official SDK and toolchains under `.tools/`.

```bash
bash scripts/setup-idf.sh
source scripts/activate-idf.sh
python3 scripts/package_firmware.py --board xiao_esp32s3_plus
```

The board profile selects ESP32-S3 with **16 MB flash**. No PSRAM or additional Plus peripherals are used. USB component versions are recorded in `dependencies.lock`. Source the activation script again in each new terminal. Firmware and its manifest are written to `firmware/dist/xiao_esp32s3_plus/`.

Connect XIAO to the laptop with a USB data cable. If necessary, hold **BOOT**, press and release **RESET**, then release BOOT to enter download mode. The port below is an example, not an automatically detected device:

```bash
firmware/installer/.venv/bin/python firmware/installer/install.py \
  --manifest firmware/dist/xiao_esp32s3_plus/manifest.json \
  --port /dev/ttyACM0 --confirm-replace
```

Install the [installer dependencies](firmware/installer/README.md) first or use its GUI. Provisioning is required: flashing binaries alone does not create a pairing PIN. Reset the board if it stays in download mode. The application exposes a USB keyboard, so the upload serial port can disappear. Enter BOOT mode again for the next flash. Firmware never types automatically at startup.

ESP-IDF logs use UART0; `idf.py -p PORT monitor` requires the appropriate UART adapter. The keyboard USB interface is not a log console. BLE status is sufficient for the normal acceptance test.

## Control window

Attach the supplied external 2.4 GHz antenna to XIAO's Wi-Fi/BT connector before powering the board. See [Seeed's installation instructions](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/). Confirm antenna installation before diagnosing unstable BLE communication.

After preparing the host, select **Enable control** in the app to enable input for **120 seconds**. **Disable control** closes the window. BLE loss, USB loss/suspend and expiry also disable it. Reconnects require explicit enabling again. BOOT has no control function in the running firmware; it is only needed to enter download mode for flashing.

Firmware and clients use **protocol v3**. Beta 0.4 adds authenticated BLE Secure Connections and a random per-installation PIN; older unencrypted prototypes must be replaced with a matching app and provisioned firmware. Application confirmation authorizes output separately from Bluetooth pairing. The updated security flow has build/test coverage but still needs physical phone/board acceptance.

## Python reference bridge

For a laptop acting as Master and a phone as USB Host, run the following commands.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/syntkey scan
.venv/bin/syntkey hello --address AA:BB:CC:DD:EE:FF --host-name "My phone"
```

Replace the address with the value returned by `scan`. The default host name is `My computer`. Confirm or change the label before sending input. Follow the English prompts to prepare the host, enable control and inspect the result.

```bash
.venv/bin/syntkey status --address AA:BB:CC:DD:EE:FF
.venv/bin/syntkey type --address AA:BB:CC:DD:EE:FF --enable-control "Hello Traveler"
.venv/bin/syntkey key --address AA:BB:CC:DD:EE:FF --enable-control TAB
.venv/bin/syntkey release --address AA:BB:CC:DD:EE:FF
```

Each CLI invocation opens a new connection. For `type` and `key`, prepare the host first and pass `--enable-control` to explicitly enable that session. The `hello` workflow asks for confirmation interactively. Text goes to the currently focused field and never implicitly adds Enter. Unsupported Unicode/control characters are rejected before the first chunk is sent.

Stdout is JSON; operator prompts use stderr. Exit codes: `0` command completed (typing still requires visual verification), `1` setup/argument/connection error, `2` operator help required or Hello test not verified, `130` interrupted.

`usb_ready` means the host configured USB and did not suspend it. It does not identify the host or focused application. `host.name` in the Hello result has source `operator` only after confirmation. The screen result stays `sent_unverified` until the operator explicitly confirms it as `verified_by_operator`. `completed` counts confirmed USB input cycles, not visible characters.

## Verification

```bash
.venv/bin/python -m unittest discover -s tests -v
PYTHONPATH=mcp/src mcp/.venv/bin/python -m pytest mcp/tests -q
bash app/tool/flutter.sh analyze
bash app/tool/flutter.sh test
source scripts/activate-idf.sh
idf.py build
```

The software tests do not replace physical BLE/USB testing. Follow [the test plan](tests_plan.md) in both directions. No firmware or app has been installed on hardware by these build commands.

## Sources

- [Seeed XIAO ESP32-S3 series and BOOT mode](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/)
- [Native ESP-IDF 5.5 setup](https://docs.espressif.com/projects/esp-idf/en/v5.5/esp32s3/get-started/index.html)
- [ESP-IDF USB HID example](https://github.com/espressif/esp-idf/tree/v5.5/examples/peripherals/usb/device/tusb_hid)
- [ESP-IDF NimBLE example](https://github.com/espressif/esp-idf/tree/v5.5/examples/bluetooth/nimble/bleprph)
- [Bleak client API](https://bleak.readthedocs.io/en/latest/api/client.html)
