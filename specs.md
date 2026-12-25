# SyntKey specification

## Purpose and roles

SyntKey is a hardware peripheral that lets an AI agent or a human operator control a connected device.

- **Host Device**: the device being controlled, connected to SyntKey through USB HID.
- **Master Device**: the phone or laptop running the control app, connected to SyntKey over BLE.
- **Operator**: provides missing information, performs steps the agent cannot complete, and verifies results when automatic feedback is unavailable.

The primary setup uses an Android phone as Master and a computer as USB Host. To reverse the setup, move the USB connection to the phone and run a Master client on the computer. Each direction requires a separate hardware acceptance test. One SyntKey controls one USB host at a time.

## Hardware and communications

- Development board: Seeed Studio XIAO ESP32S3 Plus.
- Master link: BLE GATT by default; Wi-Fi is a future extension.
- Host link: USB HID keyboard in the first prototype.
- Firmware: C/C++ with **native ESP-IDF**, using `idf.py` for build, flash and diagnostics. No Arduino or PlatformIO.
- Wire contract: [protocol v3](docs/protocol.md), shared by all clients.

## Master application

The user-facing application uses **Dart and Flutter** and lives entirely in `app/`, including platform projects, tests, tooling and documentation. Android is the primary target; a Linux desktop target supports the reverse test direction. The existing Python bridge remains a diagnostic tool and reference implementation in `bridge/`.

The first app version provides BLE discovery and connection, USB/control status, configurable host name, manual text and key input, a Hello Traveler workflow, operator confirmation and session diagnostics. The chosen agent is **Grok in the official Grok app**, connected through a custom MCP connector. The server lives in `mcp/`; the app provides an explicitly authorized 30-minute BLE bridge with Android foreground notification and Stop action. No model API key is required. OAuth protects the MCP endpoint; the phone uses a separate bridge key.

## Operator assistance

When the agent cannot perform a step or obtain information needed to proceed, it must ask the operator for the specific action or information. Dependent steps wait until the operator explicitly responds, then the task continues. Elapsed time is never treated as approval or confirmation.

Host identity and results can come from the operator when they cannot be obtained automatically. Distinguish device-reported status from operator-provided information. Sending input is not proof that the intended text appeared on the host screen.

## First acceptance scenario

The operator prepares an unlocked host with an empty focused text field and an English (US) physical keyboard layout, connects the Master app, confirms **The host is ready**, and selects **Enable control** in the app. No physical BOOT press is required during normal use. Control lasts 120 seconds and can be disabled from the app; disconnects and USB loss/suspend disable it. The client sends exactly `Hello Traveler` without Enter. The operator confirms the displayed result. Without confirmation, the result stays unverified.

## Current limits

The beta has printable ASCII input, selected single keys and modifier/key shortcuts. Grok can request the configured terminal shortcut or the Windows Run/cmd sequence. It has no screen capture, touch control, mouse support or automatic host-model detection. Beta 0.4 implements per-installation passkeys, authenticated BLE Secure Connections, saved configuration and isolated hosted accounts. Physical validation of new pairing, Windows CMD, Android background behavior and the final public HTTPS deployment remains required before broader release.

## Open-source release and ease of use

The open-source beta aims to simplify setup. The first supported board is XIAO ESP32S3 Plus; other ESP32-S3 boards require explicit profiles and hardware validation. Firmware stays on native ESP-IDF. Board profiles belong in `firmware/boards/`, app configuration and builds in `app/`, and service/deployment assets in `mcp/`.

The intended normal workflow is install firmware, pair a board, select the host profile, connect the Grok account, and use Start/Stop. Technical fields and manual relay configuration belong in Advanced. Device and relay settings should persist, while control authorization must never restart automatically. Printable ASCII/US keyboard limitations must remain visible.

The hosted service is the simplest user option, with self-hosting retained for advanced users. Configure the service origin outside version control. Verify DNS, access and deployment before advertising it as live. Hosted users must have isolated credentials, device sessions and operation ledgers; no shared operator password or bridge key may grant access to another user's device. Hosted deployment starts as an invitation-only beta.

Releases should include board-specific firmware, a consistently signed Android APK, checksums, version compatibility and first-use instructions. Development caches, personal credentials, signing keys and operational state must never enter release artifacts or version control. The repository's MIT license is retained.

## Reserved: terminal feedback through a second USB connection

Terminal-output feedback is deferred for a future release.

Candidate design: connect ESP and the Master smartphone to the host through separate USB cables. ESP remains the HID keyboard. The phone receives command output over a separate channel, potentially IP networking through Android USB tethering, and forwards it to the agent through MCP. A temporary, explicitly started host-side PowerShell/shell session would capture stdout, stderr and exit status and send authenticated, operation-correlated results to the phone. This can avoid installing a permanent SyntKey host application, but still requires executing code on the host. A USB-connected phone cannot passively read arbitrary terminal windows.

Before implementation, validate Android USB networking, host-to-phone reachability, authentication, session cleanup, output limits and Windows/Linux behavior. No screenshots, screen reading, SSH terminal agent, host helper, terminal-output capture or automatic interpretation of keyboard acknowledgements as command success is included now. Existing transport/device status remains available; additional HID LED feedback is also deferred unless separately authorized.

## Project language

All project-authored code comments, UI, messages, scripts and documentation use English. Non-ASCII test inputs are intentional protocol validation fixtures.

```mermaid
flowchart LR
    O[Operator in Grok] --> G[Grok custom MCP connector]
    G --> R[Authenticated SyntKey relay]
    R --> M[Master app on phone]
    M <-->|BLE GATT| S[SyntKey / ESP-IDF]
    S -->|USB HID| H[Host computer]
    H -. operator observes screen .-> O
```
