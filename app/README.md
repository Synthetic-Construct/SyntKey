# SyntKey Master app

The Dart/Flutter application is fully contained in this folder. It connects to SyntKey over BLE and controls the device connected to XIAO by USB HID.

In the primary setup, the app runs on an Android phone and the computer is the USB Host. The same application also has a Linux desktop target for the reverse setup. Host names are configurable and confirmed by the operator.

## Folder structure

```text
app/
├── lib/
│   ├── agent/        # Authenticated MCP relay and Android service interface
│   ├── ble/          # BLE platform adapter and transport interfaces
│   ├── protocol/     # Shared v3 wire format and reliable command session
│   ├── state/        # Operator workflow, connection lifecycle and activity
│   ├── ui/           # Connection, Control, Grok and Diagnostics screens
│   ├── app.dart      # Theme and app lifecycle
│   └── main.dart     # Production entry point
├── android/          # Android project, BLE permissions and app icon
├── linux/            # Linux desktop runner
├── test/             # Protocol, transport, workflow and widget tests
├── tool/             # Local Flutter wrapper and preview generator
├── pubspec.yaml      # App dependencies
├── pubspec.lock      # Resolved dependency versions
├── .tools/           # Ignored Flutter SDK, package cache and Gradle cache
└── build/            # Ignored APK, desktop bundle and UI previews
```

Firmware stays in `../firmware/`; the reference bridge stays in `../bridge/`. This app does not require the Python bridge to run. No model API key is needed.

## Setup and build

Validated toolchain: Flutter **3.50.0**, Dart **3.14.0**, Java **17**, Android SDK **36**, NDK **28.2.13676358**. Dependencies include Material UI 1.1.0 and Universal BLE 3.4.2. The Android SDK can be shared with other projects; all app-local Flutter/Gradle/package caches remain in this folder.

From the repository root, install the pinned Flutter SDK if it is not already present:

```bash
git clone --branch 3.50.0 --depth 1 https://github.com/flutter/flutter.git app/.tools/flutter
bash app/tool/flutter.sh pub get
bash app/tool/flutter.sh analyze
bash app/tool/flutter.sh test
bash app/tool/flutter.sh build apk --release
```

The wrapper changes to `app/`, sets local caches and disables Flutter analytics for its invocation. Set `ANDROID_HOME` if your SDK is not at `$HOME/Android/Sdk`. You can also use your own compatible Flutter SDK directly from `app/`. Network access is needed for the initial SDK/dependency downloads. Android SDK licenses must already be accepted by the operator.

App **0.4.0** requires **provisioned beta 0.4 firmware, protocol v3**. Update both the APK and XIAO firmware when upgrading from earlier versions. The wire version check rejects incompatible protocols; a protocol v3 prototype without secure pairing still needs replacement. BOOT is needed only for firmware download mode, not normal control.

APK output: **`app/build/app/outputs/flutter-apk/app-release.apk`**. Release builds require the private identity in `app/.signing/`; create it once with `python3 app/tool/create_signing_key.py`, then back it up privately. Missing signing credentials fail the release build. `build apk --debug` remains available for development. An earlier debug-signed prototype must be uninstalled before installing a release-signed APK with the same application ID; save its settings first. See [release instructions](../docs/releasing.md).

For Linux, install the Flutter Linux prerequisites (CMake, Ninja, clang and GTK 3 development files):

```bash
bash app/tool/flutter.sh build linux --debug
```

The complete desktop bundle is in `app/build/linux/x64/debug/bundle/`. Run `syntkey_master` from that bundle and keep its libraries/data alongside it. Linux BLE uses BlueZ. Compilation does not prove that the local adapter can communicate with XIAO.

## Install on Android

Transfer the APK to the phone and install it, allowing installation from that source if Android asks. Alternatively, with USB debugging explicitly enabled and the phone authorized:

```bash
adb install -r app/build/app/outputs/flutter-apk/app-release.apk
```

These instructions do not automatically install the app or change phone settings. The app requests Nearby devices permission for BLE on current Android versions; older versions may require Location access/services for scanning. It does not request screen capture or accessibility control.

## Control a computer from a phone

Before powering XIAO, attach its supplied external 2.4 GHz antenna to the Wi-Fi/BT connector. See [Seeed's antenna installation instructions](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/). A missing or poorly seated antenna can make BLE discovery or connections unreliable. Keep the phone nearby during the initial test.

1. Flash the firmware using the root ESP-IDF instructions and leave XIAO connected to the computer by a USB data cable.
2. Open **SyntKey Master** on the phone. Tap **Find SyntKey**, allow the requested permission, select the board and wait for the connection/protocol check.
3. Open **Control**. Confirm the host name. On the computer, focus an empty text field, choose English (US) for the physical keyboard and turn Caps Lock off. Check **The host is ready** only after completing these steps.
4. Tap **Enable control** in the app. Wait for the Control indicator to become active. The firmware window lasts 120 seconds. Use **Disable control** to close it early.
5. Tap **Test: Hello Traveler**. The result remains unverified until you inspect the computer screen.
6. Select **Yes, confirmed** only if the exact text appeared. Otherwise select **No, it does not match** and prepare the host again.

Custom text supports 1–1024 printable ASCII characters. Accented characters and newlines are rejected before any prefix is sent. Enter and other supported keys are separate buttons. The app neither reads the screen nor detects the host model automatically.

To reverse roles, connect XIAO by USB to the phone, run the Linux app on the computer and change **Host name** to a label such as `My phone`. Confirm phone USB host/power/cable compatibility through a separate physical test. The app is only needed on the Master, not on the USB Host.

## Failure handling and diagnostics

- One command at a time; text chunks cannot interleave with another action.
- Five-second timeout covers both BLE write and response; no automatic retries or reconnects.
- BLE exchange failures report the operation/request ID, GATT write confirmation, board reply receipt and underlying platform error when available. A timeout alone does not identify a radio or firmware fault.
- If execution is uncertain or interrupted, inspect the host before acknowledging the issue and preparing it again.
- Sent input is never automatically marked as a verified screen result.
- Outside Grok bridge mode, moving the app to the background closes BLE. An explicitly started bridge uses an Android foreground service to keep BLE active for up to 30 minutes while using Grok. Notification Stop, BLE/network failure and expiry end the session; it never reconnects automatically.
- Diagnostics shows the current connection and up to 100 in-memory events. The log does not retain full custom text and resets when the app process ends.
- Disabled command buttons show the next required step. Diagnostics records observed USB/Control state changes with timestamps; an off Control indicator alone does not establish why firmware disabled it.
- Enabling control requires explicit operator preparation in the app and confirmation from firmware, separately from authenticated BLE pairing. Beta firmware uses its unique installer PIN and encrypted Secure Connections; new provisioning requires forgetting any old bond.

## Tests and previews

`flutter test` covers protocol frames, whole-text validation, partial execution, timeouts, disconnects, stale/mismatched notifications, concurrent commands, cancelled permission/connection setup, operator verification and phone-sized layouts. Hardware is replaced with test fakes; passing tests does not establish real BLE/USB compatibility.

Optional screenshots with simulated hardware:

```bash
bash app/tool/flutter.sh test tool/preview_test.dart
```

Output: `app/build/previews/connection.png` and `verification.png`. These are UI previews, not evidence of a physical device test.

## Grok integration

The **Grok** tab selects Windows/Linux/custom host profiles, links the Master to a hosted account by code/QR and starts an operator-authorized 30-minute background bridge. Scan your pairing QR or enter the HTTPS relay URL from the invitation before choosing **Open account**. The field starts empty unless the app has a saved address or the build sets `--dart-define=SYNTKEY_SERVICE_URL=https://connect.example.com`. This build option embeds the origin in the app. Never include credentials in it. The bridge key and `device-setup.json` import are under Advanced setup. Settings persist; control consent never does. Android settings use Keystore encryption, Linux uses an owner-only configuration directory. Write tasks in the official Grok app with the SyntKey custom connector enabled. The model runs in Grok; this app executes tool requests. It cannot observe the screen. See [MCP setup](../mcp/README.md).

New secure pairing, saved settings, QR/deep links, Windows CMD and both physical device directions still need acceptance. QR scanning uses Google Play services; manual pairing codes work without the scanner. Android foreground behavior must be verified on the phone.

References: [wire protocol](../docs/protocol.md), [hardware test plan](../tests_plan.md), [Universal BLE API and platform setup](https://pub.dev/packages/universal_ble), [Flutter SDK archive](https://docs.flutter.dev/install/archive).
