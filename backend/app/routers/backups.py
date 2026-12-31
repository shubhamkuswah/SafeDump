import json
import logging
import os
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import String, cast, or_
from sqlalchemy.orm import Session

from app.auth import enforce_scope, get_current_user
from app.config import settings
from app.database import get_db
from app.models import Backup, BackupProfile, BackupStatus, User
from app.schemas import (
    BackupCreate,
    BackupNotesUpdate,
    BackupResponse,
    BackupVerifyResponse,
    DryRunRestoreRequest,
    DryRunRestoreResponse,
    PaginatedResponse,
    RetentionCleanupResponse,
    RetentionPreviewResponse,
)
from app.services.alert_service import alert_service
from app.services.audit_service import log_audit
from app.services.backup_service import (
    backup_service,
    get_storage_for_destination,
    is_backup_locked,
)
from app.services.encryption_service import decrypt_stream
from app.services.job_runner import execute_backup_job
from app.services.restore_service import restore_service
from app.services.retention_service import get_retention_candidates

logger = logging.getLogger(__name__)
router = APIRouter()


def perform_backup_task(backup_id: int) -> None:
    """Backward-compatible wrapper delegating to the shared job runner."""
    execute_backup_job(backup_id)


@router.post("", response_model=BackupResponse, status_code=status.HTTP_201_CREATED)
async def create_backup(
    request: Request,
    backup_data: BackupCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new backup job (picked up by the worker container or in-process in dev)."""
    enforce_scope(request, "backups:write")
    profile = db.query(BackupProfile).filter(
        BackupProfile.id == backup_data.profile_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Backup profile not found")

    db_backup = Backup(
        profile_id=profile.id,
        status=BackupStatus.PENDING,
    )
    db.add(db_backup)
    db.commit()
    db.refresh(db_backup)

    log_audit(
        db,
        action="backup.create",
        resource_type="backup",
        resource_id=db_backup.id,
        user=current_user,
        summary=f"Queued manual backup #{db_backup.id} for profile '{profile.name}'",
        details={"profile_id": profile.id},
    )

    if settings.RUN_SCHEDULER_IN_API:
        background_tasks.add_task(execute_backup_job, db_backup.id)
    return db_backup


@router.get("/retention-preview", response_model=RetentionPreviewResponse)
async def retention_preview(
    request: Request,
    profile_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Preview which completed backups would be deleted by the next retention cleanup."""
    enforce_scope(request, "backups:read")
    if profile_id is not None:
        prof = db.query(BackupProfile).filter(
            BackupProfile.id == profile_id,
            BackupProfile.user_id == current_user.id,
        ).first()
        if not prof:
            raise HTTPException(status_code=404, detail="Profile not found")
    return get_retention_candidates(db, user_id=current_user.id, profile_id=profile_id)


@router.post("/retention-cleanup", response_model=RetentionCleanupResponse)
async def run_retention_cleanup(
    request: Request,
    profile_id: Optional[int] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Manually execute retention cleanup for backups past their retention window."""
    enforce_scope(request, "backups:write")
    if profile_id is not None:
        prof = db.query(BackupProfile).filter(
            BackupProfile.id == profile_id,
            BackupProfile.user_id == current_user.id,
        ).first()
        if not prof:
            raise HTTPException(status_code=404, detail="Profile not found")

    preview = get_retention_candidates(db, user_id=current_user.id, profile_id=profile_id)
    deleted_count = 0
    freed_bytes = 0
    profiles_cleaned = 0

    for prof_info in preview["profiles"]:
        if not prof_info["candidates"]:
            continue
        prof_deleted = 0
        prof_bytes = 0
        for cand in prof_info["candidates"]:
            backup = db.query(Backup).filter(Backup.id == cand["id"]).first()
            if not backup:
                continue
            if backup.file_path:
                try:
                    get_storage_for_destination(db, backup.storage_destination_id).delete_file(backup.file_path)
                except Exception as exc:
                    logger.warning("Failed to delete object '%s' during manual cleanup: %s", backup.file_path, exc)
            if backup.replica_file_path and backup.replica_destination_id:
                try:
                    get_storage_for_destination(db, backup.replica_destination_id).delete_file(backup.replica_file_path)
                except Exception as exc:
                    logger.warning("Failed to delete replica '%s' during manual cleanup: %s", backup.replica_file_path, exc)
            size = int(backup.file_size or 0)
            prof_bytes += size
            freed_bytes += size
            db.delete(backup)
            deleted_count += 1
            prof_deleted += 1
        db.commit()
        if prof_deleted > 0:
            profiles_cleaned += 1
            log_audit(
                db,
                action="retention.cleanup",
                resource_type="retention",
                resource_id=prof_info["profile_id"],
                user=current_user,
                summary=(
                    f"Manual retention cleanup deleted {prof_deleted} backup(s) for "
                    f"'{prof_info['profile_name']}' ({prof_bytes} bytes freed)"
                ),
                details={
                    "manual": True,
                    "profile_id": prof_info["profile_id"],
                    "retention_days": prof_info["retention_days"],
                    "deleted_count": prof_deleted,
                    "freed_bytes": prof_bytes,
                },
            )

    return RetentionCleanupResponse(
        deleted_count=deleted_count,
        freed_bytes=freed_bytes,
        profiles_cleaned=profiles_cleaned,
    )


@router.get("", response_model=PaginatedResponse[BackupResponse])
async def list_backups(
    request: Request,
    profile_id: Optional[int] = None,
    status_filter: Optional[BackupStatus] = Query(default=None, alias="status"),
    search: Optional[str] = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List all backups with pagination and server-side filtering."""
    enforce_scope(request, "backups:read")
    query = db.query(Backup).join(BackupProfile).filter(
        BackupProfile.user_id == current_user.id
    )

    if profile_id is not None:
        query = query.filter(Backup.profile_id == profile_id)

    if status_filter is not None:
        query = query.filter(Backup.status == status_filter)

    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                cast(Backup.id, String).ilike(term),
                Backup.notes.ilike(term),
            )
        )

    total = query.count()
    backups = query.order_by(Backup.created_at.desc()).limit(limit).offset(offset).all()
    backup_responses = [BackupResponse.model_validate(b) for b in backups]

    return PaginatedResponse(
        items=backup_responses,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{backup_id}", response_model=BackupResponse)
async def get_backup(
    request: Request,
    backup_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get a specific backup."""
    enforce_scope(request, "backups:read")
    backup = db.query(Backup).join(BackupProfile).filter(
        Backup.id == backup_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not backup:
        raise HTTPException(status_code=404, detail="Backup not found")
    return backup


@router.get("/{backup_id}/download")
async def download_backup(
    backup_id: int,
    raw: bool = Query(default=False, description="Download encrypted .enc archive without decrypting"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Stream a backup file from object storage (decrypting on the fly if .enc unless raw=true)."""
    backup = db.query(Backup).join(BackupProfile).filter(
        Backup.id == backup_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not backup:
        raise HTTPException(status_code=404, detail="Backup not found")
    if backup.status != BackupStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Backup is not completed")
    if not backup.file_path:
        raise HTTPException(status_code=404, detail="Backup file not found")

    try:
        filename = os.path.basename(backup.file_path) or f"backup-{backup.id}.dump"
        target_storage = get_storage_for_destination(db, backup.storage_destination_id)
        stream = target_storage.stream_object(backup.file_path)
        if backup.file_path.endswith(".enc") and not raw:
            stream = decrypt_stream(stream)
            filename = filename[:-4]
        return StreamingResponse(
            stream,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to download backup: {e}") from e


@router.post("/{backup_id}/dry-run", response_model=DryRunRestoreResponse)
async def dry_run_restore_backup(
    backup_id: int,
    payload: Optional[DryRunRestoreRequest] = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Test-restore validation for a completed backup.
    Without a target body, validates checksum, decryption, decompression, and archive structure.
    With target credentials, also restores into a scratch database and verifies table counts.
    """
    row = (
        db.query(Backup, BackupProfile)
        .join(BackupProfile)
        .filter(Backup.id == backup_id, BackupProfile.user_id == current_user.id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Backup not found")

    backup, profile = row
    if backup.status != BackupStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Only completed backups can be test-restored")

    target = None
    if payload and payload.target_host and payload.target_database and payload.target_username:
        target = {
            "target_host": payload.target_host,
            "target_port": payload.target_port
            or (
                5432
                if profile.database_type.value == "postgresql"
                else 27017
                if profile.database_type.value == "mongodb"
                else 6379
                if profile.database_type.value == "redis"
                else 0
                if profile.database_type.value == "sqlite"
                else 3306
            ),
            "target_database": payload.target_database,
            "target_username": payload.target_username,
            "target_password": payload.target_password or "",
        }

    now = datetime.now(timezone.utc)
    try:
        result = restore_service.dry_run_restore(backup, profile, target=target, db=db)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        backup.dry_run_status = "failed"
        backup.dry_run_at = now
        backup.dry_run_details = json.dumps({"error": str(exc)[:500]})
        db.commit()
        alert_service.send_user_alert(
            db=db,
            user_id=profile.user_id,
            event_kind="verify_failure",
            title="Dry-Run Restore Failed",
            message=f"Dry-run test restore failed for backup #{backup.id} ('{profile.name}').",
            details={
                "Profile": profile.name,
                "Backup ID": str(backup.id),
                "Error": str(exc)[:500],
            },
        )
        raise HTTPException(status_code=500, detail=f"Dry-run restore failed: {exc}") from exc

    backup.dry_run_status = "passed" if result["passed"] else "failed"
    backup.dry_run_at = now
    backup.dry_run_details = json.dumps(result["summary"])
    db.commit()

    log_audit(
        db,
        action="backup.dry_run",
        resource_type="backup",
        resource_id=backup.id,
        user=current_user,
        summary=(
            f"Dry-run ({result['mode']}) {'passed' if result['passed'] else 'failed'} "
            f"for backup #{backup.id} ('{profile.name}')"
        ),
        details={"mode": result["mode"], "passed": result["passed"], "table_count": result.get("table_count")},
    )

    if not result["passed"]:
        alert_service.send_user_alert(
            db=db,
            user_id=profile.user_id,
            event_kind="verify_failure",
            title="Dry-Run Restore Failed",
            message=f"Archive validation failed for backup #{backup.id} ('{profile.name}').",
            details={
                "Profile": profile.name,
                "Backup ID": str(backup.id),
                "Reason": result["message"][:500],
            },
        )

    return DryRunRestoreResponse(
        backup_id=backup.id,
        passed=result["passed"],
        mode=result["mode"],
        checksum_verified=result["checksum_verified"],
        encrypted=result["encrypted"],
        table_count=result["table_count"],
        summary=result["summary"],
        tested_at=now,
        message=result["message"],
    )


@router.post("/{backup_id}/verify", response_model=BackupVerifyResponse)
async def verify_backup(
    backup_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Verify backup integrity in storage using streaming SHA-256 checksum comparison."""
    backup = db.query(Backup).join(BackupProfile).filter(
        Backup.id == backup_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not backup:
        raise HTTPException(status_code=404, detail="Backup not found")
    if backup.status != BackupStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Only completed backups can be verified")

    try:
        verified, expected, actual, message = backup_service.verify_backup(backup, db=db)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to verify backup: {e}") from e

    now = datetime.now(timezone.utc)
    if verified:
        if backup.checksum is None and actual is not None:
            backup.checksum = actual
        backup.verified_at = now
        db.commit()
    else:
        alert_service.send_user_alert(
            db=db,
            user_id=current_user.id,
            event_kind="verify_failure",
            title="Backup Verification Failed",
            message=f"Integrity check failed for backup #{backup.id}.",
            details={
                "Backup ID": str(backup.id),
                "Expected SHA-256": str(expected or "none"),
                "Actual SHA-256": str(actual or "none"),
                "Reason": message,
            },
        )

    log_audit(
        db,
        action="backup.verify",
        resource_type="backup",
        resource_id=backup.id,
        user=current_user,
        summary=f"Checksum verification {'passed' if verified else 'failed'} for backup #{backup.id}",
        details={"verified": verified},
    )

    return BackupVerifyResponse(
        backup_id=backup.id,
        verified=verified,
        expected_checksum=expected,
        actual_checksum=actual,
        verified_at=backup.verified_at if verified else None,
        message=message,
    )


@router.patch("/{backup_id}/notes", response_model=BackupResponse)
async def update_backup_notes(
    backup_id: int,
    payload: BackupNotesUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update backup notes."""
    backup = db.query(Backup).join(BackupProfile).filter(
        Backup.id == backup_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not backup:
        raise HTTPException(status_code=404, detail="Backup not found")

    backup.notes = payload.notes
    db.commit()
    db.refresh(backup)
    return backup


@router.delete("/{backup_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_backup(
    request: Request,
    backup_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a backup and its stored file."""
    enforce_scope(request, "backups:write")
    backup = db.query(Backup).join(BackupProfile).filter(
        Backup.id == backup_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not backup:
        raise HTTPException(status_code=404, detail="Backup not found")

    if is_backup_locked(backup):
        lock_str = backup.object_lock_until.strftime("%Y-%m-%d %H:%M UTC")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Backup #{backup_id} is immutable (S3 Object Lock {backup.object_lock_mode or 'GOVERNANCE'}) until {lock_str}.",
        )

    if backup.file_path:
        try:
            get_storage_for_destination(db, backup.storage_destination_id).delete_file(backup.file_path)
        except Exception as e:
            logger.error("Error deleting backup file '%s': %s", backup.file_path, e)
    if backup.replica_file_path and backup.replica_destination_id:
        try:
            get_storage_for_destination(db, backup.replica_destination_id).delete_file(backup.replica_file_path)
        except Exception as e:
            logger.error("Error deleting replica file '%s': %s", backup.replica_file_path, e)

    db.delete(backup)
    db.commit()
    log_audit(
        db,
        action="backup.delete",
        resource_type="backup",
        resource_id=backup_id,
        user=current_user,
        summary=f"Deleted backup #{backup_id}",
    )
    return None
