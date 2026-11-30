#!/usr/bin/env bash
set -euo pipefail

KEY_DIR="$(cd "$(dirname "$0")/.." && pwd)/infra/sftp"
KEY_PATH="${KEY_DIR}/sftp_backup_ed25519"

mkdir -p "${KEY_DIR}"

if [[ -f "${KEY_PATH}" && -f "${KEY_PATH}.pub" ]]; then
  echo "Dev SFTP keypair already exists at ${KEY_PATH}"
  exit 0
fi

ssh-keygen -t ed25519 -N "" -C "sovereign-edna-local-dev-backup" -f "${KEY_PATH}"
chmod 600 "${KEY_PATH}"
chmod 644 "${KEY_PATH}.pub"
echo "Generated local dev SFTP keypair at ${KEY_PATH}"
