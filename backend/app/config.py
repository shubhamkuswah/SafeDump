from typing import List, Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_DEFAULT_SECRETS = {
    "your-secret-key-change-in-production",
    "your-secret-key-change-in-production-use-openssl-rand-hex-32",
    "changeme",
    "secret",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Application environment: "development" or "production"
    APP_ENV: str = "development"

    # Database
    DATABASE_URL: str = "postgresql://safedump:safedump123@localhost:5432/safedump"

    # Storage Provider: "minio" or "s3"
    STORAGE_PROVIDER: str = "minio"

    # MinIO / S3 (S3_* overrides MINIO_* when provided)
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_EXTERNAL_URL: str = "http://localhost:9010"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin123"
    MINIO_BUCKET: str = "backups"
    MINIO_USE_SSL: bool = False

    S3_ENDPOINT: Optional[str] = None
    S3_EXTERNAL_URL: Optional[str] = None
    S3_ACCESS_KEY: Optional[str] = None
    S3_SECRET_KEY: Optional[str] = None
    S3_BUCKET: Optional[str] = None
    S3_USE_SSL: Optional[bool] = None

    @field_validator("S3_USE_SSL", mode="before")
    @classmethod
    def _empty_str_to_none(cls, value):
        if value == "":
            return None
        return value

    # MySQL / MariaDB TLS setting
    MYSQL_SSL: bool = False

    # Worker / Scheduler architecture
    # Set to False when running the dedicated `python -m app.worker` container (default in Docker Compose).
    RUN_SCHEDULER_IN_API: bool = True
    WORKER_POLL_INTERVAL_SECONDS: float = 1.0
    WORKER_SCHEDULE_SYNC_SECONDS: float = 10.0
    WORKER_ADVISORY_LOCK_ID: int = 742091

    # Failure alerts (optional)
    ALERT_WEBHOOK_URL: str = ""  # Slack, Discord, or generic JSON webhook URL
    ALERT_EMAIL_TO: str = ""  # Comma-separated recipient email addresses
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""
    SMTP_USE_TLS: bool = True

    # Security
    SECRET_KEY: str = "your-secret-key-change-in-production"
    ENCRYPTION_KEY: str = ""  # Fernet key (recommended in production)
    ENCRYPTION_KEYS: str = ""  # Optional rotation keyring: "k2:<new_fernet>,k1:<old_fernet>"
    METRICS_TOKEN: str = ""  # Optional bearer token for Prometheus /metrics scraping
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480  # 8 hours

    # CORS (comma-separated list of allowed origins)
    CORS_ORIGINS: str = "http://localhost:4100"

    @property
    def storage_endpoint(self) -> str:
        return self.S3_ENDPOINT or self.MINIO_ENDPOINT

    @property
    def storage_external_url(self) -> str:
        return self.S3_EXTERNAL_URL or self.MINIO_EXTERNAL_URL

    @property
    def storage_access_key(self) -> str:
        return self.S3_ACCESS_KEY or self.MINIO_ACCESS_KEY

    @property
    def storage_secret_key(self) -> str:
        return self.S3_SECRET_KEY or self.MINIO_SECRET_KEY

    @property
    def storage_bucket(self) -> str:
        return self.S3_BUCKET or self.MINIO_BUCKET

    @property
    def storage_use_ssl(self) -> bool:
        if self.S3_USE_SSL is not None:
            return self.S3_USE_SSL
        return self.MINIO_USE_SSL

    @property
    def is_using_s3(self) -> bool:
        """Check if using AWS S3 or an external S3-compatible provider."""
        return (
            self.STORAGE_PROVIDER.lower() == "s3"
            or "s3.amazonaws.com" in self.storage_endpoint.lower()
        )

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    def validate_production_settings(self) -> None:
        """Fail fast when running in production with insecure defaults."""
        if self.APP_ENV.lower() != "production":
            return

        if not self.SECRET_KEY or self.SECRET_KEY in _INSECURE_DEFAULT_SECRETS or len(self.SECRET_KEY) < 32:
            raise RuntimeError(
                "SECRET_KEY must be set to a strong random value (at least 32 characters) in production."
            )

        if not self.ENCRYPTION_KEY:
            raise RuntimeError(
                "ENCRYPTION_KEY must be set to a valid Fernet key in production."
            )


settings = Settings()
