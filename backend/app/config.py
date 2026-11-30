from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Sovereign eDNA Repository (Reference PoC)"
    environment: str = "development"

    # Database (PostgreSQL in Docker Compose / Cloud Run; supports SQLite in unit tests)
    database_url: str = "postgresql+psycopg2://edna:edna_sovereign_dev@postgres:5432/sovereign_edna"

    # Keycloak OIDC configuration (D4I back-end & front-end authorization)
    keycloak_internal_url: str = "http://keycloak:8080"
    keycloak_public_url: str = "http://localhost:8081"
    keycloak_realm: str = "sovereign-edna"
    keycloak_client_id: str = "edna-portal"
    enable_demo_persona_headers: bool = True

    # Object Storage Abstraction (MinIO / S3 or local filesystem fallback)
    storage_backend: str = "s3"  # "s3" or "local"
    local_storage_dir: str = "/tmp/ntvedna-storage"
    s3_endpoint_url: str = "http://minio:9000"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin_sovereign"
    s3_bucket_name: str = "tribal-edna-repository"
    s3_region: str = "us-west-2"

    # Partner Institution Backup Server over SFTP + SSH Key (D4I Fig. 2)
    backup_sftp_enabled: bool = True
    backup_sftp_host: str = "backup-sftp"
    backup_sftp_port: int = 22
    backup_sftp_username: str = "partnerbackup"
    backup_sftp_private_key_path: str = "/app/keys/sftp_backup_ed25519"
    backup_sftp_remote_dir: str = "/upload/backups"
    backup_encryption_passphrase: str = "poc-tribal-controlled-backup-envelope-key"

    # Cryptographic Ledger Signing Keys (Ed25519)
    ledger_keys_dir: str = "/app/keys/ledger"

    # External Biodiversity Network Publish Stub Flag
    obis_gbif_network_publish_enabled: bool = False
    obis_api_endpoint: str = "https://api.obis.org/v3/stub-ingest"
    gbif_api_endpoint: str = "https://api.gbif.org/v1/stub-ingest"

    # Local Contexts Hub API (optional live lookup; ships built-in label definitions)
    local_contexts_api_base: str = "https://localcontextshub.org/api/v1"

    # Auto-seed fictional community on startup if empty
    auto_seed: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
