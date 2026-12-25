# Security

SyntKey beta controls a real keyboard. Limit operation to hosts you own or are authorized to control. Pairing authenticates a Master, while the app's explicit Start/Stop and control window authorize output. The hosted operator and MCP client are trusted within an active session. There is no host-screen or terminal-output observation.

Supported security target: beta 0.4 app with provisioned 0.4 firmware, protocol v3. Older unencrypted prototypes are local development builds and should not be used for shared/public deployments. Use a unique board PIN, HTTPS for remote relays, private invitations and separate accounts. Control stops on disconnect/expiry and never resumes automatically. Already delivered input cannot be recalled remotely.

Do not post credentials or exploitable details in public issues. When this repository is published, use GitHub's private vulnerability reporting if the owner has enabled it; otherwise contact the repository owner privately and ask for a secure reporting channel. Include affected versions, reproducible steps and impact, with synthetic credentials. No response-time commitment is currently offered for this beta.

Maintainers must enable private vulnerability reporting before public release, review dependency advisories, restrict release signing access, verify account isolation, and test firmware/app pairing and Stop behavior on hardware. Backups and signing keys require private storage. See `mcp/deploy/README.md` for revocation, recovery and backup procedures.
