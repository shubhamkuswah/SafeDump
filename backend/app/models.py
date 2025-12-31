from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, Boolean, Enum
from sqlalchemy.orm import relationship
from datetime import datetime
import enum
from app.database import Base

class DatabaseType(str, enum.Enum):
    POSTGRESQL = "postgresql"
    MYSQL = "mysql"
    MARIADB = "mariadb"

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
    """Fixed retention policy options"""
    KEEP_FOREVER = 0  # Never delete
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
    created_at = Column(DateTime, default=datetime.utcnow)
    
    profiles = relationship("BackupProfile", back_populates="user")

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
    is_paused = Column(Boolean, default=False)  # Pause scheduled backups
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    user = relationship("User", back_populates="profiles")
    backups = relationship("Backup", back_populates="profile")

class Backup(Base):
    __tablename__ = "backups"
    
    id = Column(Integer, primary_key=True, index=True)
    profile_id = Column(Integer, ForeignKey("backup_profiles.id"), nullable=False)
    status = Column(Enum(BackupStatus), default=BackupStatus.PENDING)
    file_path = Column(String, nullable=True)  # S3 key
    file_size = Column(Integer, nullable=True)  # bytes
    notes = Column(Text, nullable=True)  # User notes/tags
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    profile = relationship("BackupProfile", back_populates="backups")
    restores = relationship("Restore", back_populates="backup")

class Restore(Base):
    __tablename__ = "restores"
    
    id = Column(Integer, primary_key=True, index=True)
    backup_id = Column(Integer, ForeignKey("backups.id"), nullable=False)
    status = Column(Enum(RestoreStatus), default=RestoreStatus.PENDING)
    target_host = Column(String, nullable=False)
    target_port = Column(Integer, nullable=False)
    target_database = Column(String, nullable=False)
    target_username = Column(String, nullable=False)
    target_password = Column(String, nullable=False)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    backup = relationship("Backup", back_populates="restores")
