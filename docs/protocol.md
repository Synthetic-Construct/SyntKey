# SyntKey BLE protocol v3

Version 3 adds atomic modifier/key shortcuts (CHORD) to the software CONTROL commands introduced in v2. Update firmware and all clients together; v1/v2 frames and responses are rejected. Service UUIDs remain unchanged. BOOT is only used for entering the hardware download mode.

One central (Master Device), one command in flight. The Master may be a phone or laptop; the USB Host Device may also be either. These roles are determined by the connections and client software, not hardcoded device models. The Dart/Flutter app in `app/` and the reference Python bridge use the same protocol. All integers are unsigned. The client must subscribe to responses before writing commands. The firmware rejects writes without that subscription.

Beta 0.4 requires authenticated BLE Secure Connections with a 16-byte encryption key and one persisted bond. The installer provisions a random six-digit passkey in NVS; an unprovisioned board does not advertise. Command writes require encryption and authentication. Reconnecting re-establishes encryption before output becomes available. Reinstalling through the installer replaces the PIN and bond. This transport-security change retains protocol v3 payloads but requires matching beta firmware and clients. Physical acceptance of the new security flow remains pending.

| Attribute | UUID | Properties |
| --- | --- | --- |
| Service | `758e0001-6ba8-4b9d-a1d4-514a53594e54` | — |
| Command | `758e0002-6ba8-4b9d-a1d4-514a53594e54` | Write with response |
| Response | `758e0003-6ba8-4b9d-a1d4-514a53594e54` | Notify |

Commands fit in the default 20-byte ATT payload. GATT write acknowledgement means accepted for processing, not execution completed. The application response arrives separately.

## Command

| Offset | Size | Meaning |
| --- | --- | --- |
| 0 | 1 | Protocol version: `3` |
| 1 | 1 | Operation |
| 2 | 2 | Request ID, little-endian, `1..65535` |
| 4 | 0–16 | Payload |

| Operation | Value | Payload |
| --- | --- | --- |
| STATUS | 1 | Empty |
| TEXT | 2 | 1–16 printable ASCII bytes (`0x20..0x7e`) |
| KEY | 3 | One USB HID usage from the table below |
| RELEASE | 4 | Empty; send all keys released, even when disarmed |
| CONTROL | 5 | One byte: `1` enables control for 120 seconds; `0` disables it |
| CHORD | 6 | Two bytes: modifier mask, USB HID key usage |

Request IDs must strictly increase in a BLE connection. The firmware consumes the ID of every syntactically valid request, including requests rejected for missing USB/arming. Repeated or older IDs receive `STALE_ID` and are not executed. There is no replay cache; responses are not reconstructed. Reconnect before exhausting IDs, then explicitly enable control again. Never retransmit uncertain text automatically, including after reconnect.

CONTROL does not type text or press a key and reports zero completed input cycles. Enabling requires an active subscribed BLE session, USB configured and awake, and a confirmed all-keys-released USB report. Disabling clears arming even if USB is absent; key release is attempted when USB is available. The response flags report the resulting state. A duplicate enable request cannot renew the window. Clients must not automatically re-enable after expiry or reconnection.

TEXT is mapped to a US keyboard. It never implicitly sends Enter. The bridge validates the entire task (1–1024 characters) before splitting into packets. KEY values: Enter `0x28`, Escape `0x29`, Backspace `0x2a`, Tab `0x2b`, Right `0x4f`, Left `0x50`, Down `0x51`, Up `0x52`. Each input is a press/release cycle; persistent held keys and arbitrary reports are not exposed.

CHORD modifiers use the low four HID bits: left CTRL `0x01`, SHIFT `0x02`, ALT `0x04`, SUPER/GUI `0x08`. Upper bits are rejected. Key usage must be `0x04..0x65`; modifier-only usages are rejected. Firmware sends one press report then an all-keys-released report, returning one completed cycle. CHORD requires the same USB/control conditions as TEXT and KEY. For example, Super+Enter with request ID 2: `03 06 02 00 08 28`. The meaning of the shortcut depends on the host’s configured bindings.

## Response (7 bytes)

| Offset | Size | Meaning |
| --- | --- | --- |
| 0 | 1 | Version `3` |
| 1 | 1 | Command operation OR `0x80` |
| 2 | 2 | Echoed request ID, little-endian |
| 4 | 1 | Result code |
| 5 | 1 | Flags: bit 0 = USB mounted and awake; bit 1 = typing armed |
| 6 | 1 | Complete input cycles in this request (TEXT characters or KEY/CHORD taps) |

Result codes: `0 OK`, `1 BAD_FRAME`, `2 BAD_VERSION`, `3 BAD_OPERATION`, `4 BAD_PAYLOAD`, `5 NOT_ARMED`, `6 USB_UNAVAILABLE`, `7 OUTPUT_FAILED`, `8 STALE_ID`.

Example: TEXT `Hi`, request ID `0x1234`, is `03 02 34 12 48 69`. A successful armed response is `03 82 34 12 00 03 02`. Enable control with request ID 1: `03 05 01 00 01`; successful response: `03 85 01 00 00 03 00`.

An OK response confirms completion of USB input report transfers, not rendering on the host's screen, the focused field, or the host's identity. A failed transfer can leave an uncertain last key even when the completed count is zero. Firmware attempts to release keys after errors/disconnection and again when USB becomes available. The host can still have processed a key whose acknowledgement was lost.

## Lifecycle and failure handling

Firmware starts disarmed. The app enables a 120-second window through CONTROL only after the operator prepares the host. BOOT has no control function in the running firmware. Disconnect, unsubscribe, NimBLE reset, USB loss/suspend, expiry and CONTROL disable typing. A connection generation tags queued requests and responses, preventing an old session's queued work from executing in a new one. The firmware queue is bounded; overflow rejects the GATT write.

Both clients allow only one command in flight and never interleave a text task with another operation. The Python bridge queues concurrent calls; the Dart session rejects concurrent calls. Both use a five-second timeout covering write and response and never retry automatically. A timeout, malformed/mismatched response, cancellation or BLE disconnect makes that session unusable. They record confirmed progress and require operator inspection. Late responses for another request ID are ignored. Help from the operator must be explicit; elapsed time is not a confirmation. The Flutter app disconnects on background/pause unless the operator explicitly started the 30-minute Grok bridge session. Android then uses a foreground service; notification Stop, expiry, BLE or relay failure end the session. It never reconnects automatically.
