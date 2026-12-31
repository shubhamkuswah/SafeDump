import os

import psutil
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import settings
from app.database import get_db
from app.models import Backup, BackupStatus, Restore, RestoreStatus, User
from app.services.backup_service import storage_service
from app.services.pg_client import get_installed_pg_versions

router = APIRouter(prefix="/api/health", tags=["Health"])


@router.get("")
async def health_check(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get detailed system health status (authenticated)."""
    health_status = {
        "database": check_database_health(db),
        "minio": check_storage_health(),
        "disk": check_disk_health(),
        "worker": check_worker_queue(db),
        "overall": "healthy",
    }

    components = [health_status["database"], health_status["minio"], health_status["disk"]]
    if any(c["status"] == "unhealthy" for c in components):
        health_status["overall"] = "unhealthy"
    elif any(c["status"] == "warning" for c in components):
        health_status["overall"] = "warning"

    return health_status


def check_database_health(db: Session) -> dict:
    """Check PostgreSQL metadata database connectivity and stats."""
    try:
        db.execute(text("SELECT 1"))

        result = db.execute(
            text("SELECT pg_database_size(current_database()) as size")
        ).fetchone()
        db_size_mb = result[0] / (1024 * 1024) if result else 0

        result = db.execute(
            text("SELECT count(*) FROM pg_stat_activity WHERE state = 'active'")
        ).fetchone()
        active_connections = result[0] if result else 0

        return {
            "status": "healthy",
            "message": "Database connection successful",
            "details": {
                "size_mb": round(db_size_mb, 2),
                "active_connections": active_connections,
                "pg_clients": get_installed_pg_versions(),
            },
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "message": f"Database connection failed: {e}",
            "details": {},
        }


def check_storage_health() -> dict:
    """Check S3/MinIO storage connectivity."""
    try:
        client = storage_service.client
        bucket_name = settings.storage_bucket
        label = "S3" if settings.is_using_s3 else "MinIO"

        if not client.bucket_exists(bucket_name):
            return {
                "status": "unhealthy",
                "message": f"Bucket '{bucket_name}' does not exist",
                "details": {},
            }

        total_size = 0
        object_count = 0
        for obj in client.list_objects(bucket_name, recursive=True):
            object_count += 1
            total_size += obj.size or 0

        return {
            "status": "healthy",
            "message": f"{label} connection successful",
            "details": {
                "bucket": bucket_name,
                "object_count": object_count,
                "total_size_mb": round(total_size / (1024 * 1024), 2),
            },
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "message": f"Storage connection failed: {e}",
            "details": {},
        }


def check_disk_health() -> dict:
    """Check available disk space for temporary backup/restore staging."""
    try:
        check_path = "/tmp" if os.path.exists("/tmp") else "/"
        disk = psutil.disk_usage(check_path)

        used_percent = disk.percent
        free_gb = disk.free / (1024 ** 3)
        total_gb = disk.total / (1024 ** 3)

        if used_percent >= 90:
            disk_status = "unhealthy"
            message = "Critical: Disk space is running out"
        elif used_percent >= 75:
            disk_status = "warning"
            message = "Warning: Disk space is getting low"
        else:
            disk_status = "healthy"
            message = "Disk space is sufficient"

        return {
            "status": disk_status,
            "message": message,
            "details": {
                "total_gb": round(total_gb, 2),
                "used_gb": round(disk.used / (1024 ** 3), 2),
                "free_gb": round(free_gb, 2),
                "used_percent": round(used_percent, 1),
            },
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "message": f"Failed to check disk space: {e}",
            "details": {},
        }


def check_worker_queue(db: Session) -> dict:
    """Report worker architecture mode and queued/in-progress job counts."""
    try:
        pending_backups = db.query(Backup).filter(Backup.status == BackupStatus.PENDING).count()
        running_backups = db.query(Backup).filter(Backup.status == BackupStatus.IN_PROGRESS).count()
        pending_restores = db.query(Restore).filter(Restore.status == RestoreStatus.PENDING).count()
        running_restores = db.query(Restore).filter(Restore.status == RestoreStatus.IN_PROGRESS).count()
        mode = "in-process" if settings.RUN_SCHEDULER_IN_API else "dedicated-worker"
        return {
            "status": "healthy",
            "message": f"Mode: {mode}",
            "details": {
                "mode": mode,
                "pending_jobs": pending_backups + pending_restores,
                "running_jobs": running_backups + running_restores,
            },
        }
    except Exception as e:
        return {
            "status": "warning",
            "message": f"Could not inspect job queue: {e}",
            "details": {},
        }
