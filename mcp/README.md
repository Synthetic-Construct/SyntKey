# SyntKey Grok connector

## Hosted accounts (beta 0.4)

Hosted accounts work without installing MCP locally. Use the HTTPS origin supplied in your invitation. The operator grants a single-use invitation. Each user creates an account, links one Master app by a ten-minute code/QR, and authorizes Grok with that account. The server separates device credentials, sessions and operation ledgers by account. Hosted OAuth registrations/tokens persist across restart; active device control does not resume.

Use the [VPS deployment guide](deploy/README.md) for Docker, TLS, administration, backups and launch checks. The account portal is at `/`, the Grok connector at `/mcp`. Pairing a replacement Master revokes the old one. The portal also provides a Disconnect Master action. The service operator remains a trusted party capable of delivering actions during explicitly authorized sessions.

The instructions below describe the **advanced, single-owner** setup, which keeps its separate operator password and `device-setup.json` import.

Use the **official Grok app** to request actions. This MCP server exposes keyboard tools; the SyntKey Flutter app relays them through BLE to the USB host. No xAI API key or separate model chat is embedded in SyntKey.

```text
Grok → HTTPS / OAuth / MCP → SyntKey relay
                               ↑ authenticated long polling
                     SyntKey Master app (Android)
                               ↓ BLE protocol v3
                        XIAO ESP32S3 Plus
                               ↓ USB HID
                         Host (computer)
```

Everything for the relay stays here: `src/`, `tests/`, `tool/`, the pinned `requirements.lock`, ignored `.venv/`, `.tools/`, `.cache/`, `.state/` and `logs/`. The Flutter app stays in `../app/`. The relay does not need a Bluetooth adapter; the Master app owns BLE.

## Local test setup

Validated with Python 3.14.3 and the official MCP Python SDK 2.3.0. Install dependencies from the repository root:

```bash
bash mcp/tool/setup.sh --tunnel
python3 mcp/tool/quickstart.py
```

The setup script uses `uv` when available (otherwise a compatible system Python and pip), creates a local virtual environment and installs the pinned dependencies. `--tunnel` downloads official cloudflared 2026.12.0 for Linux x86_64 and verifies its release SHA-256. It does not install a system service.

Quickstart runs the relay on `127.0.0.1:8787` and a temporary Cloudflare HTTPS tunnel. **Keep the process and laptop running.** Ctrl+C stops both. Each restart generates a different public URL: import the updated phone setup and reconnect the Grok connector. Existing credentials and the no-replay ledger are preserved. Access/refresh tokens and client registrations are in memory, so a server restart requires connector authorization again.

Quick Tunnels are for testing, without availability guarantees. They do not support SSE; this relay uses Streamable HTTP with JSON responses. For ongoing use, provide a stable HTTPS origin/reverse proxy and run:

```bash
bash mcp/tool/run.sh --public-url https://your-relay.example
```

Forward to `127.0.0.1:8787` and preserve the public Host header. TLS termination is the proxy's responsibility. The public origin must not include `/mcp`, a query or credentials. Keep the relay computer powered and online for either device-role direction.

## Phone and Grok setup

1. Provision **beta 0.4 firmware, protocol v3**, and install **SyntKey Master 0.4.0** from `app/build/app/outputs/flutter-apk/app-release.apk`.
2. Transfer **`mcp/.state/device-setup.json`** privately to the phone. Open SyntKey's **Grok** tab, expand **Advanced setup** and tap **Import device-setup.json**. Save Advanced setup; the app retains configuration across process restarts without restoring consent.
3. Connect SyntKey to XIAO over BLE and verify Host USB. Check that the configured terminal shortcut opens a terminal on your host. The default is **SUPER+ENTER**. Unlock the host, select an English (US) physical keyboard layout and turn Caps Lock off.
4. In the Grok tab, confirm **I authorize Grok to control this host**, tap **Start Grok bridge** and allow notifications. Android displays an ongoing notification with **Stop**. The session lasts up to **30 minutes** and permits keyboard actions, including Enter. Switching to Grok keeps BLE active during this explicitly started session.
5. In Grok's **Connect app / New custom connector**, enter the printed URL ending in **`/mcp`**. Choose OAuth if asked. The server supports dynamic client registration; do not enter the phone bridge key as an OAuth client secret. Approve access on the SyntKey authorization page using the **Operator password** from **`mcp/.state/operator.txt`**.
6. Enable the SyntKey connector for the conversation and write a request such as: **“Use SyntKey to enable control, open the terminal, then ask me to confirm it opened. After I confirm, type `Hello Traveler` without pressing Enter.”**

The operator password and phone bridge key are different credentials. Keep `.state/`, setup files and backups private. Do not paste credentials into Grok chat or commit them. The public connector URL itself is not a credential. No real device commands are sent by starting the server alone.

## Tools and results

| Tool | Purpose |
| --- | --- |
| `get_device_status` | Report the app's host name, USB/control status and terminal shortcut; no screen access |
| `set_control` | Explicitly enable the firmware's 120-second window or disable it |
| `open_terminal` | Press/release the operator-configured shortcut |
| `type_text` | Type 1–1024 printable ASCII characters, including spaces and punctuation; never adds Enter |
| `press_key` | Enter, Escape, Tab, Backspace or arrow |
| `press_shortcut` | CTRL/SHIFT/ALT/SUPER plus one supported key, including letters and F1–F12 |
| `request_operator_help` | Tell Grok to ask the operator and wait for an actual reply |

Grok must supply a fresh UUID `operation_id` for each new action. Reusing the same ID and arguments retrieves the stored attempt, never dispatches it again. A different ID is a **new action**, not a safe retry. The agent instructions prohibit replaying uncertain actions.

USB acknowledgement means **sent_unverified**, never proof of a visible terminal, entered text or command result. The agent has no screen, clipboard or terminal-output access. When feedback or a physical step is needed, it must ask the operator in Grok. The helper tool cannot itself collect the operator's answer or enforce the model's subsequent behavior.

## Session and failure behavior

- One Master and one pending action, no command backlog. The app serializes BLE operations.
- Commands expire after 60 seconds, including delivery and execution. The phone checks the absolute deadline; keep device clocks synchronized. BLE exchanges additionally time out after five seconds.
- The relay marks dispatch in SQLite before delivering. Dispatched, cancelled, expired or interrupted attempts are never redelivered, including after server restart. The ledger holds up to 10,000 attempts and then refuses new ones; stop all clients and archive state deliberately before starting a fresh ledger.
- The ledger stores IDs, argument hashes and results, not full typed input. Full input is held temporarily in memory for delivery. It is not logged by the application.
- A bridge networking error, BLE loss, notification Stop or session expiry disconnects BLE and ends remote control. There is no automatic reconnect or background restart. Outside bridge mode, leaving the app disconnects BLE as before.
- Android uses a `connectedDevice` foreground service, a cached Flutter engine and a bounded wake lock. Test background behavior on each Android device. OS process termination stops the connection and requires a manual restart.
- The MCP endpoint requires OAuth authorization-code flow with PKCE and scope `syntkey:control`. Single-owner browser consent uses the operator password; hosted consent uses each user's account. Both require a same-site cookie. The Master relay uses a separate random bearer key. Request bodies, pending approvals and registrations are bounded. Hosted authentication routes also have rate limits.
- Beta firmware adds **authenticated encrypted BLE Secure Connections** with a per-installation PIN and one bond. The new radio security flow still needs physical acceptance. MCP authentication and local BLE pairing are separate checks.

## Verification

```bash
PYTHONPATH=mcp/src mcp/.venv/bin/python -m pytest mcp/tests -q
bash app/tool/flutter.sh test test/agent_bridge_test.dart
mcp/.venv/bin/python mcp/tool/check_connector.py
```

Tests cover OAuth/PKCE, token rotation, separate credentials, HTTP MCP tool calls through the relay, expiry, cancellation, server restart and duplicate suppression. Flutter integration tests use a real local HTTP boundary with fake BLE and Android service; they check enable → terminal shortcut → punctuation text → Enter, stop, disconnect and late delivery. They do not establish a successful real Grok/Android/USB interaction. Follow the [hardware test plan](../tests_plan.md).

`check_connector.py` requires the running HTTPS relay and its private local configuration. It checks public access protection, completes OAuth, lists tools and reads status without requesting any keyboard action. Its temporary tokens are revoked at the end. Passing this check does not authorize or configure the user's Grok account.

Also test the real consent form with Chromium and Node 22+:

```bash
node mcp/tool/check_browser_auth.mjs
```

Set `CHROMIUM` if the executable is not `/usr/bin/chromium`. This uses a separate temporary browser profile, submits the actual password form, intercepts a test callback locally and exchanges the returned code with PKCE. No authorization code is sent to the test callback domain, and issued tokens are revoked. Unlike an HTTP-only check, it exercises browser Content Security Policy: the form must permit the registered callback origin as well as the local POST destination. It neither signs into Grok nor sends keyboard commands.

Sources: [Grok connectors](https://docs.grok.com/grok/connectors), [custom MCP tunneling](https://docs.grok.com/grok/connectors/custom-mcp-tunneling), [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/), [Android BLE background guidance](https://developer.android.com/develop/connectivity/bluetooth/ble/background).
