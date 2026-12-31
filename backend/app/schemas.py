from datetime import datetime
from enum import Enum
from typing import Generic, List, Optional, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated response."""
    items: List[T]
    total: int
    limit: int
    offset: int


class DatabaseType(str, Enum):
    POSTGRESQL = "postgresql"
    MYSQL = "mysql"
    MARIADB = "mariadb"
    MONGODB = "mongodb"
    REDIS = "redis"
    SQLITE = "sqlite"


class BackupStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class RestoreStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


# User schemas
class UserCreate(BaseModel):
    email: EmailStr
    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=8, max_length=128)


class UserLogin(BaseModel):
    username: str
    password: str


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    username: str
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str


class TokenData(BaseModel):
    username: Optional[str] = None


# Backup Profile schemas
class BackupProfileCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    database_type: DatabaseType
    host: str = Field(default="local", min_length=1)
    port: int = Field(default=0, ge=0, le=65535)
    database_name: str = Field(..., min_length=1)
    username: str = Field(default="")
    password: str = Field(default="")
    schedule_cron: Optional[str] = None
    retention_days: int = Field(default=30, ge=0)
    compression: bool = True
    encryption: bool = False
    auto_verify: bool = True
    verify_schedule_cron: Optional[str] = None
    verify_target_host: Optional[str] = None
    verify_target_port: Optional[int] = Field(default=None, ge=0, le=65535)
    verify_target_database: Optional[str] = None
    verify_target_username: Optional[str] = None
    verify_target_password: Optional[str] = None
    heartbeat_url: Optional[str] = Field(default=None, max_length=1024)
    primary_destination_id: Optional[int] = None
    secondary_destination_id: Optional[int] = None


class BackupProfileUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    database_type: Optional[DatabaseType] = None
    host: Optional[str] = Field(default=None, min_length=1)
    port: Optional[int] = Field(default=None, ge=0, le=65535)
    database_name: Optional[str] = Field(default=None, min_length=1)
    username: Optional[str] = None
    password: Optional[str] = None
    schedule_cron: Optional[str] = None
    retention_days: Optional[int] = Field(default=None, ge=0)
    compression: Optional[bool] = None
    encryption: Optional[bool] = None
    auto_verify: Optional[bool] = None
    verify_schedule_cron: Optional[str] = None
    verify_target_host: Optional[str] = None
    verify_target_port: Optional[int] = Field(default=None, ge=0, le=65535)
    verify_target_database: Optional[str] = None
    verify_target_username: Optional[str] = None
    verify_target_password: Optional[str] = None
    clear_verify_target: bool = False
    heartbeat_url: Optional[str] = Field(default=None, max_length=1024)
    clear_heartbeat: bool = False
    primary_destination_id: Optional[int] = None
    secondary_destination_id: Optional[int] = None


class TestConnectionRequest(BaseModel):
    profile_id: Optional[int] = None
    database_type: DatabaseType
    host: str = Field(default="local", min_length=1)
    port: int = Field(default=0, ge=0, le=65535)
    database_name: str = Field(..., min_length=1)
    username: str = Field(default="")
    password: Optional[str] = None


class BackupProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    name: str
    database_type: DatabaseType
    host: str
    port: int
    database_name: str
    username: str
    schedule_cron: Optional[str]
    retention_days: int
    compression: bool
    encryption: bool
    auto_verify: bool = True
    verify_schedule_cron: Optional[str] = None
    verify_target_host: Optional[str] = None
    verify_target_port: Optional[int] = None
    verify_target_database: Optional[str] = None
    verify_target_username: Optional[str] = None
    verify_target_password_configured: bool = False
    heartbeat_configured: bool = False
    heartbeat_url_preview: Optional[str] = None
    primary_destination_id: Optional[int] = None
    secondary_destination_id: Optional[int] = None
    is_paused: bool
    created_at: datetime
    updated_at: datetime


# Backup schemas
class BackupCreate(BaseModel):
    profile_id: int


class BackupNotesUpdate(BaseModel):
    notes: str = Field(default="", max_length=2000)


class BackupVerifyResponse(BaseModel):
    backup_id: int
    verified: bool
    expected_checksum: Optional[str]
    actual_checksum: Optional[str]
    verified_at: Optional[datetime]
    message: str


class DryRunRestoreRequest(BaseModel):
    """Optional scratch database target for a live test restore."""
    target_host: Optional[str] = None
    target_port: Optional[int] = Field(default=None, ge=1, le=65535)
    target_database: Optional[str] = None
    target_username: Optional[str] = None
    target_password: Optional[str] = None


class DryRunRestoreResponse(BaseModel):
    backup_id: int
    passed: bool
    mode: str  # "archive" or "live_restore"
    checksum_verified: bool
    encrypted: bool
    table_count: Optional[int] = None
    summary: dict = Field(default_factory=dict)
    tested_at: datetime
    message: str


class AlertStatusResponse(BaseModel):
    webhook_configured: bool
    webhook_type: Optional[str] = None
    email_configured: bool
    email_recipient_count: int


class AlertTestResponse(BaseModel):
    configured: bool
    results: dict
    message: str


class UserAlertSettingsResponse(BaseModel):
    webhook_enabled: bool = False
    webhook_configured: bool = False
    webhook_url_preview: Optional[str] = None
    webhook_type: Optional[str] = None
    email_enabled: bool = False
    alert_email_to: str = ""
    smtp_server_configured: bool = False
    notify_on_backup_failure: bool = True
    notify_on_restore_failure: bool = True
    notify_on_verify_failure: bool = True
    using_env_webhook_fallback: bool = False
    using_env_email_fallback: bool = False


class UserAlertSettingsUpdate(BaseModel):
    webhook_enabled: bool = False
    webhook_url: Optional[str] = Field(default=None, max_length=1024)
    clear_webhook: bool = False
    email_enabled: bool = False
    alert_email_to: str = Field(default="", max_length=500)
    notify_on_backup_failure: bool = True
    notify_on_restore_failure: bool = True
    notify_on_verify_failure: bool = True


class BackupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    profile_id: int
    status: BackupStatus
    file_path: Optional[str]
    storage_destination_id: Optional[int] = None
    replica_destination_id: Optional[int] = None
    replica_file_path: Optional[str] = None
    replica_status: Optional[str] = None
    replica_error: Optional[str] = None
    object_lock_until: Optional[datetime] = None
    object_lock_mode: Optional[str] = None
    file_size: Optional[int]
    checksum: Optional[str] = None
    verified_at: Optional[datetime] = None
    dry_run_status: Optional[str] = None
    dry_run_at: Optional[datetime] = None
    dry_run_details: Optional[str] = None
    notes: Optional[str]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    error_message: Optional[str]
    created_at: datetime


# Restore schemas
class RestoreCreate(BaseModel):
    backup_id: int
    target_host: str = Field(default="local", min_length=1)
    target_port: int = Field(default=0, ge=0, le=65535)
    target_database: str = Field(..., min_length=1)
    target_username: str = Field(default="")
    target_password: str = Field(default="")


class RestoreResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    backup_id: int
    status: RestoreStatus
    target_host: str
    target_port: int
    target_database: str
    target_username: str
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    error_message: Optional[str]
    created_at: datetime


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    username: str
    action: str
    resource_type: str
    resource_id: Optional[int] = None
    summary: str
    details: Optional[str] = None
    created_at: datetime


class RetentionCandidate(BaseModel):
    id: int
    file_path: Optional[str] = None
    file_size: int = 0
    created_at: datetime
    age_days: int


class RetentionProfilePreview(BaseModel):
    profile_id: int
    profile_name: str
    database_type: str
    retention_days: int
    cutoff_at: Optional[datetime] = None
    candidate_count: int = 0
    candidate_bytes: int = 0
    candidates: List[RetentionCandidate] = Field(default_factory=list)


class RetentionPreviewResponse(BaseModel):
    total_backups: int = 0
    total_bytes: int = 0
    profiles: List[RetentionProfilePreview] = Field(default_factory=list)


class RetentionCleanupResponse(BaseModel):
    deleted_count: int = 0
    freed_bytes: int = 0
    profiles_cleaned: int = 0


class ApiTokenCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    scopes: List[str] = Field(default_factory=lambda: ["backups:read", "backups:write", "profiles:read"])
    expires_in_days: Optional[int] = Field(default=None, ge=1, le=3650)


class ApiTokenResponse(BaseModel):
    id: int
    name: str
    token_prefix: str
    scopes: List[str]
    expires_at: Optional[datetime] = None
    last_used_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    created_at: datetime


class ApiTokenCreatedResponse(ApiTokenResponse):
    token: str  # Shown once upon creation


class StorageDestinationCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    provider: str = Field(default="s3", pattern="^(minio|s3|r2|b2|custom)$")
    endpoint: str = Field(..., min_length=1, max_length=255)
    external_url: Optional[str] = Field(default=None, max_length=255)
    bucket: str = Field(..., min_length=1, max_length=255)
    region: Optional[str] = Field(default=None, max_length=64)
    use_ssl: bool = True
    access_key: str = Field(..., min_length=1)
    secret_key: str = Field(..., min_length=1)
    object_lock_enabled: bool = False
    object_lock_mode: Optional[str] = Field(default="GOVERNANCE", pattern="^(GOVERNANCE|COMPLIANCE)$")
    object_lock_days: int = Field(default=0, ge=0, le=3650)


class StorageDestinationUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    provider: Optional[str] = Field(default=None, pattern="^(minio|s3|r2|b2|custom)$")
    endpoint: Optional[str] = Field(default=None, min_length=1, max_length=255)
    external_url: Optional[str] = Field(default=None, max_length=255)
    bucket: Optional[str] = Field(default=None, min_length=1, max_length=255)
    region: Optional[str] = Field(default=None, max_length=64)
    use_ssl: Optional[bool] = None
    access_key: Optional[str] = None
    secret_key: Optional[str] = None
    object_lock_enabled: Optional[bool] = None
    object_lock_mode: Optional[str] = Field(default=None, pattern="^(GOVERNANCE|COMPLIANCE)$")
    object_lock_days: Optional[int] = Field(default=None, ge=0, le=3650)


class StorageDestinationResponse(BaseModel):
    id: int
    name: str
    provider: str
    endpoint: str
    external_url: Optional[str] = None
    bucket: str
    region: Optional[str] = None
    use_ssl: bool
    access_key_preview: str
    object_lock_enabled: bool
    object_lock_mode: Optional[str] = None
    object_lock_days: int
    created_at: datetime
    updated_at: datetime


class KeyringStatusResponse(BaseModel):
    active_key_id: str
    key_ids: List[str]
    key_count: int
    rotation_enabled: bool


class ReencryptResponse(BaseModel):
    active_key_id: str
    reencrypted_count: int
    message: str
