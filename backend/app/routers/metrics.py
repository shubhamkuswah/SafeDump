"""
Zero-dependency Prometheus exposition endpoint (`GET /metrics`).

Auth rules:
  - Accepts `Authorization: Bearer <METRICS_TOKEN>` when `METRICS_TOKEN` is configured.
  - Accepts a valid user JWT or scoped API token with `metrics:read`.
  - In development with `METRICS_TOKEN` unset, allows unauthenticated scraping for convenience.
  - In production with `METRICS_TOKEN` unset, requires bearer auth.
"""
import hmac
from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import API_TOKEN_PREFIX, hash_api_token
from app.config import settings
from app.database import get_db
from app.models import ApiToken, Backup, BackupProfile, BackupStatus, Restore, RestoreStatus

router = APIRouter(tags=["Metrics"])


def _esc(val: object) -> str:
    return str(val).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _labels(**kwargs: object) -> str:
    if not kwargs:
        return ""
    pairs = [f'{k}="{_esc(v)}"' for k, v in kwargs.items()]
    return "{" + ",".join(pairs) + "}"


def _authorize_metrics(request: Request, db: Session) -> None:
    auth_header = request.headers.get("Authorization", "")
    token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""

    if token:
        if settings.METRICS_TOKEN and hmac.compare_digest(token, settings.METRICS_TOKEN):
            return
        if token.startswith(API_TOKEN_PREFIX):
            digest = hash_api_token(token)
            row = (
                db.query(ApiToken)
                .filter(ApiToken.token_hash == digest, ApiToken.revoked_at.is_(None))
                .first()
            )
            if row is not None:
                if row.expires_at is not None:
                    exp = row.expires_at
                    if exp.tzinfo is None:
                        exp = exp.replace(tzinfo=timezone.utc)
                    if exp < datetime.now(timezone.utc):
                        row = None
                if row is not None:
                    scopes = {s.strip() for s in (row.scopes or "").split(",") if s.strip()}
                    if "*" in scopes or "metrics:read" in scopes:
                        row.last_used_at = datetime.now(timezone.utc)
                        db.commit()
                        return
        else:
            try:
                payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
                if payload.get("sub"):
                    return
            except jwt.InvalidTokenError:
                pass
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid metrics bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if settings.METRICS_TOKEN or settings.APP_ENV.lower() == "production":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Metrics endpoint requires Authorization: Bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )


@router.get("/metrics")
async def prometheus_metrics(request: Request, db: Session = Depends(get_db)):
    _authorize_metrics(request, db)

    lines: list[str] = [
        "# HELP safedump_build_info SafeDump build metadata.",
        "# TYPE safedump_build_info gauge",
        f'safedump_build_info{_labels(version="0.9.0")} 1',
    ]

    # Backups by status
    lines.append("# HELP safedump_backups_total Total number of backups by status.")
    lines.append("# TYPE safedump_backups_total gauge")
    backup_counts = dict(
        db.query(Backup.status, func.count(Backup.id)).group_by(Backup.status).all()
    )
    for st in BackupStatus:
        lines.append(f"safedump_backups_total{_labels(status=st.value)} {backup_counts.get(st, 0)}")

    # Restores by status
    lines.append("# HELP safedump_restores_total Total number of restores by status.")
    lines.append("# TYPE safedump_restores_total gauge")
    restore_counts = dict(
        db.query(Restore.status, func.count(Restore.id)).group_by(Restore.status).all()
    )
    for st in RestoreStatus:
        lines.append(f"safedump_restores_total{_labels(status=st.value)} {restore_counts.get(st, 0)}")

    # Worker queue depth
    pending_jobs = backup_counts.get(BackupStatus.PENDING, 0) + restore_counts.get(RestoreStatus.PENDING, 0)
    running_jobs = backup_counts.get(BackupStatus.IN_PROGRESS, 0) + restore_counts.get(RestoreStatus.IN_PROGRESS, 0)
    lines.append("# HELP safedump_worker_queue_jobs Number of pending or running background jobs.")
    lines.append("# TYPE safedump_worker_queue_jobs gauge")
    lines.append(f'safedump_worker_queue_jobs{_labels(state="pending")} {pending_jobs}')
    lines.append(f'safedump_worker_queue_jobs{_labels(state="running")} {running_jobs}')

    # Total stored bytes across completed backups
    total_bytes = (
        db.query(func.sum(Backup.file_size))
        .filter(Backup.status == BackupStatus.COMPLETED)
        .scalar()
        or 0
    )
    lines.append("# HELP safedump_storage_bytes_total Total size of completed backups in object storage.")
    lines.append("# TYPE safedump_storage_bytes_total gauge")
    lines.append(f"safedump_storage_bytes_total {int(total_bytes)}")

    failed_replicas = db.query(func.count(Backup.id)).filter(Backup.replica_status == "failed").scalar() or 0
    lines.append("# HELP safedump_backup_replicas_failed Backups whose secondary off-site mirror failed.")
    lines.append("# TYPE safedump_backup_replicas_failed gauge")
    lines.append(f"safedump_backup_replicas_failed {int(failed_replicas)}")

    # Profile counts + per-profile freshness metrics
    profiles = db.query(BackupProfile).order_by(BackupProfile.id.asc()).all()
    prof_buckets: dict[tuple[str, str], int] = {}
    for p in profiles:
        key = (p.database_type.value, "true" if p.is_paused else "false")
        prof_buckets[key] = prof_buckets.get(key, 0) + 1

    lines.append("# HELP safedump_profiles_total Total backup profiles grouped by engine and pause state.")
    lines.append("# TYPE safedump_profiles_total gauge")
    for (db_type, paused), cnt in sorted(prof_buckets.items()):
        lines.append(f"safedump_profiles_total{_labels(database_type=db_type, paused=paused)} {cnt}")

    lines.append("# HELP safedump_profile_last_backup_timestamp_seconds Unix timestamp of latest finished backup.")
    lines.append("# TYPE safedump_profile_last_backup_timestamp_seconds gauge")
    lines.append("# HELP safedump_profile_last_backup_success 1 if latest finished backup completed, else 0.")
    lines.append("# TYPE safedump_profile_last_backup_success gauge")
    lines.append("# HELP safedump_profile_last_backup_size_bytes Size in bytes of latest completed backup.")
    lines.append("# TYPE safedump_profile_last_backup_size_bytes gauge")
    lines.append("# HELP safedump_profile_dry_run_passed 1 if latest tested backup passed dry-run, else 0.")
    lines.append("# TYPE safedump_profile_dry_run_passed gauge")

    for p in profiles:
        lbl = _labels(profile_id=p.id, profile_name=p.name, database_type=p.database_type.value)
        latest = (
            db.query(Backup)
            .filter(
                Backup.profile_id == p.id,
                Backup.status.in_([BackupStatus.COMPLETED, BackupStatus.FAILED]),
            )
            .order_by(Backup.created_at.desc(), Backup.id.desc())
            .first()
        )
        if latest:
            ts = latest.completed_at or latest.created_at
            if ts:
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                lines.append(f"safedump_profile_last_backup_timestamp_seconds{lbl} {int(ts.timestamp())}")
            lines.append(
                f"safedump_profile_last_backup_success{lbl} {1 if latest.status == BackupStatus.COMPLETED else 0}"
            )
            if latest.file_size is not None and latest.status == BackupStatus.COMPLETED:
                lines.append(f"safedump_profile_last_backup_size_bytes{lbl} {int(latest.file_size)}")
            if latest.dry_run_status in ("passed", "failed"):
                lines.append(
                    f"safedump_profile_dry_run_passed{lbl} {1 if latest.dry_run_status == 'passed' else 0}"
                )

    return Response(
        content="\n".join(lines) + "\n",
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
