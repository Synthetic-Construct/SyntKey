# SyntKey test plan

## Beta 0.4 preparation

Local verification completed:

- 29 Python/native C++ protocol and controller tests.
- 22 MCP tests, including two-account isolation, credential rotation, persistence, portal CSRF/invitations and account recovery revocation.
- 46 Flutter checks, including removal of credentials from the form when changing the relay, Windows Run/cmd/Enter ordering and preserving confirmed progress after partial failure. Static analysis passed; the licenses UI also passed the widget checks. Phone previews include the new Grok setup screen without overflow.
- Signed Android release APK 0.4.0+6 built and verified using `apksigner`. Linux debug build passed.
- Native ESP-IDF 5.5 XIAO ESP32S3 Plus 16 MB profile built and packaged with hashes and secure BLE configuration. No new firmware was flashed in this beta preparation.
- Four installer tests cover modified firmware rejection, wrong flash-size rejection before writing, actual NVS generation and temporary provisioning cleanup. The Linux executable passes `--verify-only` with the packaged manifest, without opening USB. The GUI itself and physical flashing still need operator acceptance.
- Docker Compose configuration and image build passed. A disposable, non-root, read-only container served its hosted portal; real Chromium submitted hosted-account OAuth consent, followed the allowed cross-origin callback, and completed PKCE. The test stopped and removed the container. No real Grok session or HID action was used.
- Installer source archives/notices and explicit-allowlist local release packaging are prepared. GitHub-hosted CI and the Windows executable are not verified locally.

An earlier connector test passed after the consent fix. The hosted service and secure BLE release still require separate acceptance tests.

### Required physical and deployment acceptance

1. Provision the board using the installer, save the PIN, RESET, and remove old phone bonds. Pair with the correct PIN; verify a wrong PIN and an unpaired peer cannot send control commands. Reconnect and verify encryption resumes but control does not.
2. Verify saved app setup after restart, account pairing by code/QR/deep link, replacing/revoking a Master, and explicit fresh consent before every bridge session. Test QR fallback with Play services unavailable.
3. Use a harmless text editor for spaces/punctuation and stop/expiry/disconnect tests. Do not send sample text with shell metacharacters into an executable terminal prompt.
4. On Windows, explicitly select the Windows profile, request open_terminal, visually confirm CMD and separately verify a harmless command. Linux retains its operator-configured shortcut. Do not infer success from USB acknowledgement.
5. Test Android background/screen-off and notification Stop on a phone, BLE and Internet loss, host USB suspend and both device-role directions.
6. Deploy only the separate connect subdomain, leaving the main website intact; verify final DNS, TLS renewal, Grok OAuth, account isolation, revocation and stopped-service backup/restore. Do not publish invitations before these checks.

Terminal-output feedback via a second USB phone connection remains deferred as described in `specs.md`.

## Test environments

| Direction | Master Device | Host Device | SyntKey connection |
| --- | --- | --- | --- |
| Primary | Android phone, Flutter app | Computer | BLE to phone, USB to computer |
| Reverse | Computer, Flutter app or Python bridge | Android phone | BLE to computer, USB to phone |

Board: Seeed Studio XIAO ESP32S3 Plus. The same firmware and protocol are used in both directions. Host names are provided and confirmed by the operator.

## Automated checks

From the repository root:

```bash
.venv/bin/python -m unittest discover -s tests -v
PYTHONPATH=mcp/src mcp/.venv/bin/python -m pytest mcp/tests -q
bash app/tool/flutter.sh analyze
bash app/tool/flutter.sh test
source scripts/activate-idf.sh
idf.py build
```

Python/native C++ tests cover whole-input validation, 20-byte frames, the wire contract, duplicate IDs, arming, USB interruption, partial execution, lost responses and operator-assisted workflow. Flutter tests cover the same wire contract, BLE session timeouts, disconnects, concurrent commands, permission denial, cancellation during permission/connection setup, configurable host roles, operator verification and phone-sized layouts.

Build the client targets separately:

```bash
bash app/tool/flutter.sh build apk --release
bash app/tool/flutter.sh build linux --debug
```

Automated tests use fake BLE/USB output. Successful tests and builds do not prove physical BLE communication, USB enumeration or host screen behavior.

## Hardware acceptance: primary direction

Early hardware tests verified native ESP-IDF flashing and USB keyboard enumeration on Linux. An intermittent BLE disconnection, Android error 133 and USB re-enumeration were observed. An external antenna was missing during part of testing. The cause remains unconfirmed. Verify the antenna before repeating the test.

App 0.1.1 added disabled-button guidance and USB/control diagnostics. App 0.1.2 distinguishes GATT write confirmation from a board response and preserves exchange errors. App 0.2.0 and protocol v2 moved control authorization from BOOT to the app. Firmware flashing succeeded, but the board remained in the ROM download interface and required a manual reset. These results do not establish typing success.

Run the following checks with the board and phone:

Prerequisite: with XIAO unplugged, attach its supplied external 2.4 GHz antenna to the Wi-Fi/BT connector. Keep the phone nearby and check that BLE and Host USB remain active for at least one minute before enabling control and typing. Use app 0.4.0 with provisioned beta 0.4 firmware and protocol v3. Earlier observations cover prototype versions only.

1. Provision XIAO with the installer and verify that it starts as a USB keyboard without typing anything automatically.
2. Leave XIAO connected by USB to the computer. Confirm that the computer powers and enumerates it.
3. Install SyntKey Master on the phone. Grant Nearby devices permission, scan, select XIAO and connect.
4. Check BLE, host USB and control status. Before **Enable control** is selected, input must be rejected/disabled. BOOT must not enable control.
5. Open an empty text field on the computer, use English (US), turn Caps Lock off and confirm preparation in the app.
6. Select **Enable control** in the app. Send `Hello Traveler`; verify exact text with no trailing Enter.
7. Select **Yes, confirmed** only after inspecting the host. A negative or absent confirmation must not become verified success.
8. Send more than 16 characters and verify order, completeness and absence of duplicates.
9. Interrupt BLE while typing. The client must stop, preserve confirmed progress, request operator inspection and never replay the text after reconnect.
10. Check control expiry after 120 seconds, **Disable control**, USB removal/suspend and BLE disconnect. Enabling again must require an explicit app action.
11. Outside Grok bridge mode, move the app to the background. It must end its session and must not reconnect or resume typing automatically on return.
12. Enter BOOT download mode and verify that another `idf.py flash` succeeds.

## Reverse direction

Move the USB connection to the phone and use the Linux app or Python bridge on the computer as Master. Repeat enumeration, permissions, arming, text, failure and verification checks. Phone USB host mode, power and cable/adapter compatibility must be confirmed physically. Set a generic host label such as `My phone` and confirm it manually.

## Grok connector acceptance

App 0.3.0 and protocol v3 added MCP relay mode, Android foreground service and atomic key shortcuts. Automated results: 29 Python/native C++ tests, 41 Flutter checks (including four HTTP-to-fake-BLE integration tests and previews), 12 MCP/OAuth/relay tests; Flutter analysis, native ESP-IDF, Android release and Linux debug builds passed. Protocol v3 was flashed to XIAO with all written-image hashes verified. Runtime connection and physical input with this version still require operator confirmation.

The public HTTPS tunnel also passed a read-only connector check: unauthenticated MCP/bridge calls were rejected, OAuth consent and PKCE completed, MCP initialized, all seven tools were listed, and device status reported the bridge offline. No HID tool was invoked. This proves the relay's public transport and authentication with the test client, not Grok acceptance. After flashing, the last USB check still showed the ROM interface `303a:1001`; press RESET without BOOT before connecting the new app.

1. Start the HTTPS relay as described in `mcp/README.md`. Unauthorized MCP and bridge calls must return 401. Connect Grok with OAuth, using the separate operator password.
2. Import the private setup JSON on the phone, connect BLE, verify Host USB, authorize the host and start the Grok bridge. Allow notifications and verify the ongoing notification has Stop.
3. Switch to the official Grok app. Check that the bridge and BLE remain active. Ask Grok to report status, enable control and open the terminal. Verify the shortcut configured for the host. Grok must ask the operator to confirm the visible result.
4. After confirming the terminal opened, ask Grok to type `Hello Traveler ! @#$%^&*` **without Enter**. Verify exact text. Do not execute this arbitrary sample in the shell. Clear the line manually after inspection.
5. For a separate execution test, ask Grok to type `printf 'Hello Traveler\n'` and press Enter. Verify output and prompt, then report the result in Grok. USB acknowledgement must remain distinct from that operator report.
6. Stop from the Android notification; verify BLE disconnects and no further action is accepted. Repeat with BLE loss and Internet loss. Reconnect manually and confirm there is no replay.
7. Verify firmware control expiry at 120 seconds and bridge expiry at 30 minutes. Firmware enabling is a separate explicit tool action, not an automatic keepalive. Check Android screen-off/background behavior on the test phone.
8. Reuse an operation ID and confirm no duplicate input. Restart the relay after an interrupted request and confirm the ledger prevents replay. A new tunnel URL requires new phone setup and Grok authorization.
9. Ask for information unavailable through keyboard input (screen text, host-specific details, credentials). Grok must ask the operator and wait for an actual response; the helper tool itself cannot enforce model behavior.
10. Repeat with reversed roles after configuring the appropriate host shortcut. Confirm the terminal application and shortcut available on the phone with the operator.

Automated tests use fake hardware and do not prove Grok discovery, OAuth acceptance in Grok, Android background operation or actual host output. These acceptance checks remain open until observed.

## Browser OAuth regression

An earlier version displayed "Approval expired" even with the correct password. Chromium reproduction confirmed that the consent page's `form-action 'self'` policy blocked the cross-origin 303 return after consuming the approval ticket. Re-submitting then produced the reported expiry error. Earlier HTTP-only checks did not enforce browser CSP and missed this failure.

The consent policy now permits only self and the SDK-validated registered callback origin. Unsafe callback authorities are rejected before registration. All 18 MCP tests passed, including callback policy restrictions and rejection of an unregistered redirect. The deployed server passed `node mcp/tool/check_browser_auth.mjs`: real Chromium form submission, intercepted cross-origin callback, state verification and PKCE code exchange. Repeat the acceptance test in Grok with a fresh connector authorization.
