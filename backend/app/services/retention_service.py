"""Shared read-only retention candidate computation (safe to import from API workers)."""
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.models import Backup, BackupProfile, BackupStatus


def get_retention_candidates(
    db: Session,
    *,
    user_id: Optional[int] = None,
    profile_id: Optional[int] = None,
    now: Optional[datetime] = None,
) -> Dict:
    """Compute which completed backups would be deleted by retention cleanup right now."""
    ref_now = now or datetime.now(timezone.utc)
    query = db.query(BackupProfile)
    if user_id is not None:
        query = query.filter(BackupProfile.user_id == user_id)
    if profile_id is not None:
        query = query.filter(BackupProfile.id == profile_id)
    profiles = query.order_by(BackupProfile.id.asc()).all()

    total_backups = 0
    total_bytes = 0
    profile_previews: List[Dict] = []

    for profile in profiles:
        if profile.retention_days == 0:
            profile_previews.append(
                {
                    "profile_id": profile.id,
                    "profile_name": profile.name,
                    "database_type": profile.database_type.value,
                    "retention_days": 0,
                    "cutoff_at": None,
                    "candidate_count": 0,
                    "candidate_bytes": 0,
                    "candidates": [],
                }
            )
            continue

        cutoff_date = ref_now - timedelta(days=profile.retention_days)
        old_backups = (
            db.query(Backup)
            .filter(
                Backup.profile_id == profile.id,
                Backup.status == BackupStatus.COMPLETED,
                Backup.created_at < cutoff_date,
            )
            .order_by(Backup.created_at.asc())
            .all()
        )
        candidates = []
        profile_bytes = 0
        for b in old_backups:
            until = getattr(b, "object_lock_until", None)
            if until is not None:
                if until.tzinfo is None:
                    until = until.replace(tzinfo=timezone.utc)
                if until > ref_now:
                    # Skip immutable backups protected by S3 Object Lock
                    continue
            size = int(b.file_size or 0)
            profile_bytes += size
            created = b.created_at
            if created and created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            age_days = max(0, (ref_now - created).days) if created else 0
            candidates.append(
                {
                    "id": b.id,
                    "file_path": b.file_path,
                    "file_size": size,
                    "created_at": created,
                    "age_days": age_days,
                }
            )

        total_backups += len(candidates)
        total_bytes += profile_bytes
        profile_previews.append(
            {
                "profile_id": profile.id,
                "profile_name": profile.name,
                "database_type": profile.database_type.value,
                "retention_days": profile.retention_days,
                "cutoff_at": cutoff_date,
                "candidate_count": len(candidates),
                "candidate_bytes": profile_bytes,
                "candidates": candidates,
            }
        )

    return {
        "total_backups": total_backups,
        "total_bytes": total_bytes,
        "profiles": profile_previews,
    }
