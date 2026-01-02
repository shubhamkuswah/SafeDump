from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text
import psutil
import os
from app.database import get_db
from app.services.backup_service import backup_service
from app.config import settings

router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("/")
async def health_check(db: Session = Depends(get_db)):
    """Get system health status including DB, MinIO, and disk space"""
    
    health_status = {
        "database": check_database_health(db),
        "minio": check_minio_health(),
        "disk": check_disk_health(),
        "overall": "healthy"
    }
    
    # Set overall status based on components
    if any(component["status"] == "unhealthy" for component in [
        health_status["database"],
        health_status["minio"],
        health_status["disk"]
    ]):
        health_status["overall"] = "unhealthy"
    elif any(component["status"] == "warning" for component in [
        health_status["database"],
        health_status["minio"],
        health_status["disk"]
    ]):
        health_status["overall"] = "warning"
    
    return health_status


def check_database_health(db: Session) -> dict:
    """Check PostgreSQL database connectivity and stats"""
    try:
        # Test connection with a simple query
        db.execute(text("SELECT 1"))
        
        # Get database size
        result = db.execute(text(
            "SELECT pg_database_size(current_database()) as size"
        )).fetchone()
        
        db_size_mb = result[0] / (1024 * 1024) if result else 0
        
        # Get active connections
        result = db.execute(text(
            "SELECT count(*) FROM pg_stat_activity WHERE state = 'active'"
        )).fetchone()
        
        active_connections = result[0] if result else 0
        
        return {
            "status": "healthy",
            "message": "Database connection successful",
            "details": {
                "size_mb": round(db_size_mb, 2),
                "active_connections": active_connections
            }
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "message": f"Database connection failed: {str(e)}",
            "details": {}
        }


def check_minio_health() -> dict:
    """Check MinIO storage connectivity"""
    try:
        # Access MinIO client through storage service
        minio_client = backup_service.storage.client
        bucket_name = settings.MINIO_BUCKET
        
        # Try to get bucket info
        bucket = minio_client.bucket_exists(bucket_name)
        
        if not bucket:
            return {
                "status": "unhealthy",
                "message": f"Bucket '{bucket_name}' does not exist",
                "details": {}
            }
        
        # Get bucket stats (simplified - MinIO Python client doesn't provide direct stats)
        objects = list(minio_client.list_objects(bucket_name))
        total_size = sum(obj.size for obj in objects if obj.size)
        object_count = len(objects)
        
        return {
            "status": "healthy",
            "message": "MinIO connection successful",
            "details": {
                "bucket": bucket_name,
                "object_count": object_count,
                "total_size_mb": round(total_size / (1024 * 1024), 2)
            }
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "message": f"MinIO connection failed: {str(e)}",
            "details": {}
        }


def check_disk_health() -> dict:
    """Check available disk space"""
    try:
        # Get disk usage for the backup directory
        backup_path = "/app/backups"  # Adjust based on your volume mount
        
        if not os.path.exists(backup_path):
            backup_path = "/"  # Fallback to root if backup path doesn't exist
        
        disk = psutil.disk_usage(backup_path)
        
        # Calculate percentages
        used_percent = disk.percent
        free_gb = disk.free / (1024 ** 3)
        total_gb = disk.total / (1024 ** 3)
        
        # Determine status based on usage
        if used_percent >= 90:
            status = "unhealthy"
            message = "Critical: Disk space is running out"
        elif used_percent >= 75:
            status = "warning"
            message = "Warning: Disk space is getting low"
        else:
            status = "healthy"
            message = "Disk space is sufficient"
        
        return {
            "status": status,
            "message": message,
            "details": {
                "total_gb": round(total_gb, 2),
                "used_gb": round(disk.used / (1024 ** 3), 2),
                "free_gb": round(free_gb, 2),
                "used_percent": round(used_percent, 1)
            }
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "message": f"Failed to check disk space: {str(e)}",
            "details": {}
        }
