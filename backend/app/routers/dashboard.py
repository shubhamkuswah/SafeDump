from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import datetime, timedelta
from app.database import get_db
from app.models import User, BackupProfile, Backup, BackupStatus
from app.auth import get_current_user
from app.services.backup_service import storage_service

router = APIRouter()

@router.get("/stats")
async def get_dashboard_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get dashboard statistics"""
    
    # Total profiles
    total_profiles = db.query(BackupProfile).filter(
        BackupProfile.user_id == current_user.id
    ).count()
    
    # Total backups
    total_backups = db.query(Backup).join(BackupProfile).filter(
        BackupProfile.user_id == current_user.id
    ).count()
    
    # Completed backups
    completed_backups = db.query(Backup).join(BackupProfile).filter(
        BackupProfile.user_id == current_user.id,
        Backup.status == BackupStatus.COMPLETED
    ).count()
    
    # Failed backups (last 7 days)
    seven_days_ago = datetime.utcnow() - timedelta(days=7)
    recent_failures = db.query(Backup).join(BackupProfile).filter(
        BackupProfile.user_id == current_user.id,
        Backup.status == BackupStatus.FAILED,
        Backup.created_at >= seven_days_ago
    ).all()
    
    # Total storage used
    total_storage = db.query(func.sum(Backup.file_size)).join(BackupProfile).filter(
        BackupProfile.user_id == current_user.id,
        Backup.status == BackupStatus.COMPLETED
    ).scalar() or 0
    
    # Success rate (last 30 days)
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    recent_backups = db.query(Backup).join(BackupProfile).filter(
        BackupProfile.user_id == current_user.id,
        Backup.created_at >= thirty_days_ago,
        Backup.status.in_([BackupStatus.COMPLETED, BackupStatus.FAILED])
    ).all()
    
    success_count = sum(1 for b in recent_backups if b.status == BackupStatus.COMPLETED)
    success_rate = (success_count / len(recent_backups) * 100) if recent_backups else 0
    
    # Next scheduled backups
    from app.services.scheduler_service import scheduler_service
    scheduled_jobs = []
    for profile in db.query(BackupProfile).filter(
        BackupProfile.user_id == current_user.id,
        BackupProfile.schedule_cron.isnot(None),
        BackupProfile.schedule_cron != ""
    ).all():
        job = scheduler_service.scheduler.get_job(f"backup_profile_{profile.id}")
        if job and job.next_run_time:
            scheduled_jobs.append({
                "profile_id": profile.id,
                "profile_name": profile.name,
                "next_run": job.next_run_time.isoformat()
            })
    
    # Sort by next run time
    scheduled_jobs.sort(key=lambda x: x["next_run"])
    
    return {
        "total_profiles": total_profiles,
        "total_backups": total_backups,
        "completed_backups": completed_backups,
        "failed_backups": len(recent_failures),
        "total_storage_bytes": total_storage,
        "success_rate": round(success_rate, 1),
        "recent_failures": [
            {
                "id": b.id,
                "profile_id": b.profile_id,
                "error": b.error_message,
                "created_at": b.created_at.isoformat()
            }
            for b in recent_failures[:5]  # Last 5 failures
        ],
        "next_scheduled_backups": scheduled_jobs[:5]  # Next 5 scheduled
    }
