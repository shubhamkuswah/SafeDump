import enum
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DatabaseType(str, enum.Enum):
    POSTGRESQL = "postgresql"
    MYSQL = "mysql"
    MARIADB = "mariadb"
    MONGODB = "mongodb"
    REDIS = "redis"
    SQLITE = "sqlite"


class BackupStatus(str, enum.Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class RestoreStatus(str, enum.Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class RetentionPolicy(int, enum.Enum):
    """Fixed retention policy options."""
    KEEP_FOREVER = 0
    DAYS_7 = 7
    DAYS_30 = 30
    DAYS_90 = 90
    DAYS_180 = 180
    DAYS_365 = 365


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    username = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    profiles = relationship(
        "BackupProfile",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    alert_settings = relationship(
        "UserAlertSettings",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    audit_logs = relationship(
        "AuditLog",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    api_tokens = relationship(
        "ApiToken",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    storage_destinations = relationship(
        "StorageDestination",
        back_populates="user",
        cascade="all, delete-orphan",
    )


class UserAlertSettings(Base):
    __tablename__ = "user_alert_settings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    webhook_enabled = Column(Boolean, default=False)
    webhook_url_encrypted = Column(String, nullable=True)
    email_enabled = Column(Boolean, default=False)
    alert_email_to = Column(String, nullable=True)  # Comma-separated recipients
    notify_on_backup_failure = Column(Boolean, default=True)
    notify_on_restore_failure = Column(Boolean, default=True)
    notify_on_verify_failure = Column(Boolean, default=True)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    user = relationship("User", back_populates="alert_settings")


class BackupProfile(Base):
    __tablename__ = "backup_profiles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String, nullable=False)
    database_type = Column(Enum(DatabaseType), nullable=False)
    host = Column(String, nullable=False)
    port = Column(Integer, nullable=False)
    database_name = Column(String, nullable=False)
    username = Column(String, nullable=False)
    encrypted_password = Column(String, nullable=False)
    schedule_cron = Column(String, nullable=True)  # e.g., "0 2 * * *"
    retention_days = Column(Integer, default=30)
    compression = Column(Boolean, default=True)
    encryption = Column(Boolean, default=False)
    auto_verify = Column(Boolean, default=True)
    verify_schedule_cron = Column(String, nullable=True)  # Optional separate dry-run cron
    verify_target_host = Column(String, nullable=True)
    verify_target_port = Column(Integer, nullable=True)
    verify_target_database = Column(String, nullable=True)
    verify_target_username = Column(String, nullable=True)
    verify_target_password_encrypted = Column(String, nullable=True)
    heartbeat_url_encrypted = Column(String, nullable=True)  # Healthchecks.io / Uptime Kuma push URL
    primary_destination_id = Column(
        Integer, ForeignKey("storage_destinations.id", ondelete="SET NULL"), nullable=True
    )
    secondary_destination_id = Column(
        Integer, ForeignKey("storage_destinations.id", ondelete="SET NULL"), nullable=True
    )
    is_paused = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    user = relationship("User", back_populates="profiles")
    backups = relationship(
        "Backup",
        back_populates="profile",
        cascade="all, delete-orphan",
    )


class Backup(Base):
    __tablename__ = "backups"

    id = Column(Integer, primary_key=True, index=True)
    profile_id = Column(Integer, ForeignKey("backup_profiles.id"), nullable=False)
    status = Column(Enum(BackupStatus), default=BackupStatus.PENDING)
    file_path = Column(String, nullable=True)  # S3/MinIO object key
    storage_destination_id = Column(
        Integer, ForeignKey("storage_destinations.id", ondelete="SET NULL"), nullable=True
    )
    replica_destination_id = Column(
        Integer, ForeignKey("storage_destinations.id", ondelete="SET NULL"), nullable=True
    )
    replica_file_path = Column(String, nullable=True)
    replica_status = Column(String(24), nullable=True)  # "completed" or "failed"
    replica_error = Column(Text, nullable=True)
    object_lock_until = Column(DateTime(timezone=True), nullable=True)
    object_lock_mode = Column(String(16), nullable=True)  # "GOVERNANCE" or "COMPLIANCE"
    file_size = Column(Integer, nullable=True)  # bytes
    checksum = Column(String(64), nullable=True)  # SHA-256 hex digest
    verified_at = Column(DateTime(timezone=True), nullable=True)
    dry_run_status = Column(String(32), nullable=True)  # "passed" or "failed"
    dry_run_at = Column(DateTime(timezone=True), nullable=True)
    dry_run_details = Column(Text, nullable=True)  # JSON summary
    notes = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    profile = relationship("BackupProfile", back_populates="backups")
    restores = relationship(
        "Restore",
        back_populates="backup",
        cascade="all, delete-orphan",
    )


class Restore(Base):
    __tablename__ = "restores"

    id = Column(Integer, primary_key=True, index=True)
    backup_id = Column(Integer, ForeignKey("backups.id"), nullable=False)
    status = Column(Enum(RestoreStatus), default=RestoreStatus.PENDING)
    target_host = Column(String, nullable=False)
    target_port = Column(Integer, nullable=False)
    target_database = Column(String, nullable=False)
    target_username = Column(String, nullable=False)
    # Encrypted transiently while pending/in_progress, cleared upon completion/failure.
    target_password = Column(String, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    backup = relationship("Backup", back_populates="restores")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    username = Column(String(64), nullable=False)
    action = Column(String(64), nullable=False, index=True)
    resource_type = Column(String(32), nullable=False, index=True)
    resource_id = Column(Integer, nullable=True)
    summary = Column(String(500), nullable=False)
    details = Column(Text, nullable=True)  # Sanitized JSON metadata
    created_at = Column(DateTime(timezone=True), default=_utcnow, index=True)

    user = relationship("User", back_populates="audit_logs")


class ApiToken(Base):
    __tablename__ = "api_tokens"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    token_prefix = Column(String(20), nullable=False)
    token_hash = Column(String(64), unique=True, index=True, nullable=False)
    scopes = Column(String(255), nullable=False, default="backups:read,backups:write,profiles:read")
    expires_at = Column(DateTime(timezone=True), nullable=True)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    user = relationship("User", back_populates="api_tokens")


class StorageDestination(Base):
    __tablename__ = "storage_destinations"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    provider = Column(String(32), nullable=False, default="s3")  # minio, s3, r2, b2, custom
    endpoint = Column(String(255), nullable=False)
    external_url = Column(String(255), nullable=True)
    bucket = Column(String(255), nullable=False)
    region = Column(String(64), nullable=True)
    use_ssl = Column(Boolean, default=True)
    access_key_encrypted = Column(String, nullable=False)
    secret_key_encrypted = Column(String, nullable=False)
    object_lock_enabled = Column(Boolean, default=False)
    object_lock_mode = Column(String(16), nullable=True)  # GOVERNANCE or COMPLIANCE
    object_lock_days = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    user = relationship("User", back_populates="storage_destinations")
