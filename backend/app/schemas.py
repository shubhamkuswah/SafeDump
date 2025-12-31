from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List, Generic, TypeVar
from datetime import datetime
from enum import Enum

T = TypeVar('T')

class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated response"""
    items: List[T]
    total: int
    limit: int
    offset: int

class DatabaseType(str, Enum):
    POSTGRESQL = "postgresql"
    MYSQL = "mysql"
    MARIADB = "mariadb"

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
    username: str
    password: str

class UserLogin(BaseModel):
    username: str
    password: str

class UserResponse(BaseModel):
    id: int
    email: str
    username: str
    created_at: datetime
    
    class Config:
        from_attributes = True

class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    username: Optional[str] = None

# Backup Profile schemas
class BackupProfileCreate(BaseModel):
    name: str
    database_type: DatabaseType
    host: str
    port: int
    database_name: str
    username: str
    password: str
    schedule_cron: Optional[str] = None
    retention_days: int = 30
    compression: bool = True
    encryption: bool = False

class BackupProfileUpdate(BaseModel):
    name: Optional[str] = None
    host: Optional[str] = None
    port: Optional[int] = None
    database_name: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None
    schedule_cron: Optional[str] = None
    retention_days: Optional[int] = None
    compression: Optional[bool] = None
    encryption: Optional[bool] = None

class BackupProfileResponse(BaseModel):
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
    is_paused: bool
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True

# Backup schemas
class BackupCreate(BaseModel):
    profile_id: int

class BackupResponse(BaseModel):
    id: int
    profile_id: int
    status: BackupStatus
    file_path: Optional[str]
    file_size: Optional[int]
    notes: Optional[str]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    error_message: Optional[str]
    created_at: datetime
    
    class Config:
        from_attributes = True

# Restore schemas
class RestoreCreate(BaseModel):
    backup_id: int
    target_host: str
    target_port: int
    target_database: str
    target_username: str
    target_password: str

class RestoreResponse(BaseModel):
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
    
    class Config:
        from_attributes = True
