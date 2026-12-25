# Hosted beta deployment

Choose a dedicated HTTPS subdomain for the relay. Replace `connect.example.com` in the proxy examples and instructions with your own hostname. Keep server addresses and access credentials out of version control.

The normal user needs an account invitation and the Master app, not a server. This service is invitation-only beta software. One process owns the SQLite account database and per-account operation ledgers; do not configure multiple workers or replicas. The app must remain online during control.

## Install

1. Point an `A` record for `connect` to the VPS IPv4 address. Add `AAAA` only if IPv6 is configured on that VPS.
2. Install Docker with Compose on the VPS if it is not already available. Copy this repository (without private state, SDKs or build caches) to a dedicated directory.
3. Check that localhost port 8787 is unused. Compose requires `SYNTKEY_PUBLIC_URL` for every command. Set it in the shell or in an ignored `mcp/deploy/.env` file. Run the following commands from the repository root.

   ```sh
   export SYNTKEY_PUBLIC_URL=https://connect.example.com
   docker compose -f mcp/deploy/compose.yaml build
   docker compose -f mcp/deploy/compose.yaml up -d
   docker compose -f mcp/deploy/compose.yaml ps
   ```

4. Add the separate subdomain to the existing reverse proxy. Use `Caddyfile.example` for Caddy or adapt `nginx.conf.example` for nginx with a valid TLS certificate. Validate the complete proxy configuration before reloading. Do not start a second proxy competing for ports 80/443.
5. Check `https://connect.example.com/` and create an invitation:

   ```sh
   docker compose -f mcp/deploy/compose.yaml exec connect syntkey-admin --state-dir /state invite
   ```

Share the printed invitation privately. It expires in seven days and can be used once. Users choose their own username/password, pair the app with a ten-minute code or QR, then add `https://connect.example.com/mcp` to Grok. They approve the connector with their own account credentials. Neither the ESP pairing PIN nor the app bridge key is their account password.

Compose exposes the service **only on localhost**. Forwarded headers are trusted inside this isolated container because the sole published ingress is the local reverse proxy; both examples overwrite `X-Forwarded-For`. Do not change the binding to `0.0.0.0`, expose container networking publicly, or publish port 8787 through a firewall. Keep the public ingress on HTTPS. No TLS interception or third-party analytics belong on these routes.

The DNS record, proxy, public origin and HTTPS relay URL in the app must use the same hostname. Changing the origin requires reconnecting OAuth clients.

## Operations

```sh
# Status and private service logs (HTTP access logging is disabled)
docker compose -f mcp/deploy/compose.yaml ps
docker compose -f mcp/deploy/compose.yaml logs --tail=80 connect
# List accounts
docker compose -f mcp/deploy/compose.yaml exec connect syntkey-admin --state-dir /state users
# Revoke a lost account/device and stop pending sessions
docker compose -f mcp/deploy/compose.yaml exec connect syntkey-admin --state-dir /state disable USERNAME
docker compose -f mcp/deploy/compose.yaml restart connect
# Reset a password interactively (not in command arguments or shell history)
docker compose -f mcp/deploy/compose.yaml exec connect syntkey-admin --state-dir /state reset-password USERNAME
docker compose -f mcp/deploy/compose.yaml restart connect
# Stop without deleting accounts or ledgers
docker compose -f mcp/deploy/compose.yaml down
```

Password recovery requires verifying the account owner outside the service. Restart after account administration to discard pending authorization codes and in-flight sessions. Users must explicitly reconnect and Start again. Never replay a command after restart. A command already delivered to hardware cannot be recalled remotely.

Back up the **whole** `syntkey-state` volume while the service is stopped, with owner-only permissions and encrypted off-server storage. It includes account password hashes, OAuth client credentials, tokens' hashes, pairing records and operation ledgers. Restore accounts and operation ledgers together. Never restore an old snapshot into an active service: disconnect Masters and inspect hosts first. Test restore before a public launch. `docker compose down -v` deletes this data; do not use it for routine updates.

Update by building the new image and using `up -d`; retain the previous image and a stopped-service backup for rollback. Review database migrations before downgrading. Keep one instance, monitor disk space and restrict invitations to the size you can support. Expired account sessions, codes and tokens are pruned on use; operation IDs remain in their ledgers to prevent replay.

## Acceptance before invitations

- Account A cannot observe or control account B (automated coverage in `tests/test_hosted.py`).
- Real browser signup, QR/deep link and Grok OAuth consent work over the final HTTPS origin.
- Android pairs with freshly provisioned hardware and persists setup across app restarts.
- Windows CMD opening and Linux terminal shortcut are checked on actual hosts.
- Stop, network loss, BLE loss, expiry, server restart and account revocation prevent new output.
- Backup/restore, certificate renewal and log handling are verified by the operator.

Local tests do not certify the public service. The hosted service can deliver commands to an active Master and is therefore trusted; operators should keep sessions short and supervise the host. There is no screen capture or terminal-output return channel in this release.
