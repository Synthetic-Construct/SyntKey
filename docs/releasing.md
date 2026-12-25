# Beta 0.4 release preparation

App version **0.4.0+6**, firmware package **0.4.0-beta.1**, BLE protocol **3**, MCP package **0.4.0**. Protocol payloads remain v3, but authentication is a release-level compatibility change. Publish the matching app, installer and board firmware together.

## Changes

- Unique installer-generated six-digit BLE PIN, Secure Connections authentication and one bonded Master.
- Installer checks image hashes, ESP32-S3 chip and board flash size before writing; no developer SDK is required by the compiled installer.
- App retains host/profile/relay setup, supports code/QR/deep-link account pairing, and offers Windows Run → cmd → Enter.
- Invitation-only hosted accounts isolate app credentials, OAuth identities and command ledgers. Self-hosting remains supported.
- Terminal output through a second phone USB connection is reserved in the specification, not implemented.

## Upgrade from a prototype

Stop the Grok bridge. Save any needed relay setup privately. Earlier APKs were signed with a development key; Android cannot update them directly to the new release identity. Uninstall the prototype, install the new APK, then configure it again. A future release using the same private release key can update normally.

Install firmware through the installer to create NVS pairing setup. Save its PIN, press RESET without BOOT, forget any old Bluetooth pairing and pair again. BOOT is only needed for flashing. A direct `idf.py flash` on an unprovisioned board will not create the PIN. Updating without provisioning can retain existing NVS and bonds; use the installer for the documented beta flow.

Hosted accounts use their own passwords; the legacy single-owner operator password does not create a hosted account. Configure the deployment origin separately and verify DNS and HTTPS before sharing invitations. Stop all active sessions before updating a server; inspect hosts after an interrupted command and never replay it automatically.

## Maintainer build

1. Run `.github/workflows/checks.yml` or the equivalent local tests. Record physical acceptance separately in `tests_plan.md`.
2. Create the Android release identity once with `python3 app/tool/create_signing_key.py`. Back up `app/.signing/` privately; losing it prevents updates under the same signing identity. Build with `bash app/tool/flutter.sh build apk --release`. Verify the signature with Android SDK `apksigner verify --print-certs`.
3. Activate ESP-IDF 5.5 and run `python3 scripts/package_firmware.py --board xiao_esp32s3_plus`. Its manifest and SHA256SUMS accompany the three firmware images; provisioning is generated per installation.
4. Build the installer on each target OS using `firmware/installer/build.py`. On Linux install `patchelf==0.18.0.0` as a build dependency for standalone Python runtimes. Run `collect_sources.py` in the same environment to add exact-version sources and notices. Review the dependency inventory and all bundled runtime/native-library licenses before publishing.
5. The manual **Build beta artifacts (no publication)** workflow creates Android, board and Windows/Linux installer artifacts. It does not publish releases or deploy servers. Configure the `release` environment with the existing key and properties encoded as `SYNTKEY_KEYSTORE_BASE64` and `SYNTKEY_SIGNING_PROPERTIES_BASE64`; do not generate a different identity in CI. Protect this environment and keep secrets unavailable to pull requests.
6. Publish only the APK, complete installer directories, board package, checksums and user instructions after acceptance. Use an explicit allowlist. Never archive the whole working tree: it contains ignored private credentials, SDKs and caches. Keep third-party sources/notices with installer artifacts. Recompute archive hashes after final packaging.

The MIT repository license covers project-authored code. Bundled third-party components keep their licenses; notably esptool is GPL-2.0-or-later. A standalone installer must include the corresponding source and notices, not only an executable. Flutter's license registry supplies app dependency notices through Diagnostics → Open-source licenses.

## Current acceptance status

Local app tests, static analysis, signed APK, native firmware builds and hosted-account integration tests are recorded in `tests_plan.md`. The container and installer have separate smoke checks. GitHub-hosted CI, Windows installer execution, actual secure BLE pairing, Windows CMD, production DNS/TLS and backup restore remain unverified until explicitly recorded. No GitHub publication or public VPS deployment is implied by these files.
