from datetime import datetime, timedelta, timezone

from apscheduler.triggers.cron import CronTrigger
from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Backup, BackupProfile, BackupStatus, User

router = APIRouter()


@router.get("/stats")
async def get_dashboard_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get dashboard statistics (stateless; safe across multiple API workers)."""
    now = datetime.now(timezone.utc)

    total_profiles = db.query(BackupProfile).filter(
        BackupProfile.user_id == current_user.id
    ).count()

    total_backups = db.query(Backup).join(BackupProfile).filter(
        BackupProfile.user_id == current_user.id
    ).count()

    completed_backups = db.query(Backup).join(BackupProfile).filter(
        BackupProfile.user_id == current_user.id,
        Backup.status == BackupStatus.COMPLETED,
    ).count()

    seven_days_ago = now - timedelta(days=7)
    recent_failures = (
        db.query(Backup, BackupProfile.name)
        .join(BackupProfile)
        .filter(
            BackupProfile.user_id == current_user.id,
            Backup.status == BackupStatus.FAILED,
            Backup.created_at >= seven_days_ago,
        )
        .order_by(Backup.created_at.desc())
        .all()
    )

    total_storage = (
        db.query(func.sum(Backup.file_size))
        .join(BackupProfile)
        .filter(
            BackupProfile.user_id == current_user.id,
            Backup.status == BackupStatus.COMPLETED,
        )
        .scalar()
        or 0
    )

    thirty_days_ago = now - timedelta(days=30)
    recent_backups = db.query(Backup).join(BackupProfile).filter(
        BackupProfile.user_id == current_user.id,
        Backup.created_at >= thirty_days_ago,
        Backup.status.in_([BackupStatus.COMPLETED, BackupStatus.FAILED]),
    ).all()

    success_count = sum(1 for b in recent_backups if b.status == BackupStatus.COMPLETED)
    success_rate = (success_count / len(recent_backups) * 100) if recent_backups else 0

    scheduled_jobs = []
    scheduled_verifications = []
    scheduled_profiles = db.query(BackupProfile).filter(
        BackupProfile.user_id == current_user.id,
        BackupProfile.is_paused == False,  # noqa: E712
    ).all()
    for profile in scheduled_profiles:
        if profile.schedule_cron and profile.schedule_cron.strip():
            try:
                trigger = CronTrigger.from_crontab(profile.schedule_cron)
                next_run = trigger.get_next_fire_time(None, now)
                if next_run:
                    scheduled_jobs.append({
                        "profile_id": profile.id,
                        "profile_name": profile.name,
                        "next_run": next_run.isoformat(),
                    })
            except ValueError:
                pass
        if profile.verify_schedule_cron and profile.verify_schedule_cron.strip():
            try:
                vtrigger = CronTrigger.from_crontab(profile.verify_schedule_cron)
                vnext = vtrigger.get_next_fire_time(None, now)
                if vnext:
                    scheduled_verifications.append({
                        "profile_id": profile.id,
                        "profile_name": profile.name,
                        "mode": "live_restore" if profile.verify_target_database else "archive",
                        "next_run": vnext.isoformat(),
                    })
            except ValueError:
                pass

    scheduled_jobs.sort(key=lambda x: x["next_run"])
    scheduled_verifications.sort(key=lambda x: x["next_run"])

    return {
        "total_profiles": total_profiles,
        "total_backups": total_backups,
        "completed_backups": completed_backups,
        "failed_backups": len(recent_failures),
        "total_storage_bytes": total_storage,
        "success_rate": round(success_rate, 1),
        "recent_failures": [
            {
                "id": backup.id,
                "profile_id": backup.profile_id,
                "profile_name": profile_name,
                "error": backup.error_message,
                "created_at": backup.created_at.isoformat(),
            }
            for backup, profile_name in recent_failures[:5]
        ],
        "next_scheduled_backups": scheduled_jobs[:5],
        "next_scheduled_verifications": scheduled_verifications[:5],
    }
