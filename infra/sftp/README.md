# Local Development SFTP Backup Keys

Run `./scripts/init-dev-keys.sh` from the repository root to generate an ephemeral Ed25519 SSH keypair (`sftp_backup_ed25519` and `sftp_backup_ed25519.pub`) for the local `backup-sftp` Docker Compose service.

Both key files are gitignored and must never be committed. In production deployments, mount keys via your cloud secret manager or hardware-backed Kubernetes secrets.
