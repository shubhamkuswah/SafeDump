import json
import logging
import os
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import String, cast, or_
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import SessionLocal, get_db
from app.models import Backup, BackupProfile, BackupStatus, User
from app.schemas import (
    BackupCreate,
    BackupNotesUpdate,
    BackupResponse,
    BackupVerifyResponse,
    DryRunRestoreRequest,
    DryRunRestoreResponse,
    PaginatedResponse,
)
from app.services.alert_service import alert_service
from app.services.backup_service import backup_service
from app.services.encryption_service import decrypt_stream
from app.services.restore_service import restore_service

logger = logging.getLogger(__name__)
router = APIRouter()


def perform_backup_task(backup_id: int) -> None:
    """Background task to perform the actual backup using its own DB session."""
    db = SessionLocal()
    try:
        backup = db.query(Backup).filter(Backup.id == backup_id).first()
        if not backup:
            return

        profile = db.query(BackupProfile).filter(BackupProfile.id == backup.profile_id).first()
        if not profile:
            backup.status = BackupStatus.FAILED
            backup.error_message = "Backup profile not found"
            backup.completed_at = datetime.now(timezone.utc)
            db.commit()
            return

        try:
            backup.status = BackupStatus.IN_PROGRESS
            backup.started_at = datetime.now(timezone.utc)
            db.commit()

            s3_path, file_size, checksum = backup_service.create_backup(profile, backup_id)

            backup.status = BackupStatus.COMPLETED
            backup.file_path = s3_path
            backup.file_size = file_size
            backup.checksum = checksum
            backup.completed_at = datetime.now(timezone.utc)
            db.commit()

            if getattr(profile, "auto_verify", True):
                restore_service.run_auto_verify(db, backup, profile)
        except Exception as e:
            logger.exception("Backup %d failed", backup_id)
            backup.status = BackupStatus.FAILED
            backup.error_message = str(e)
            backup.completed_at = datetime.now(timezone.utc)
            db.commit()
            alert_service.send_user_alert(
                db=db,
                user_id=profile.user_id,
                event_kind="backup_failure",
                title="Backup Failed",
                message=f"Backup #{backup_id} failed for profile '{profile.name}'.",
                details={
                    "Profile": profile.name,
                    "Database": f"{profile.database_type.value}://{profile.host}:{profile.port}/{profile.database_name}",
                    "Backup ID": str(backup_id),
                    "Error": str(e)[:500],
                },
            )
    finally:
        db.close()


@router.post("", response_model=BackupResponse, status_code=status.HTTP_201_CREATED)
async def create_backup(
    backup_data: BackupCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new backup for a profile."""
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

    background_tasks.add_task(perform_backup_task, db_backup.id)
    return db_backup


@router.get("", response_model=PaginatedResponse[BackupResponse])
async def list_backups(
    profile_id: Optional[int] = None,
    status_filter: Optional[BackupStatus] = Query(default=None, alias="status"),
    search: Optional[str] = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List all backups with pagination and server-side filtering."""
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
    backup_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get a specific backup."""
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
        stream = backup_service.storage.stream_object(backup.file_path)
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
                else 3306
            ),
            "target_database": payload.target_database,
            "target_username": payload.target_username,
            "target_password": payload.target_password or "",
        }

    now = datetime.now(timezone.utc)
    try:
        result = restore_service.dry_run_restore(backup, profile, target=target)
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
        verified, expected, actual, message = backup_service.verify_backup(backup)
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
    backup_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a backup and its stored file."""
    backup = db.query(Backup).join(BackupProfile).filter(
        Backup.id == backup_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not backup:
        raise HTTPException(status_code=404, detail="Backup not found")

    if backup.file_path:
        try:
            backup_service.storage.delete_file(backup.file_path)
        except Exception as e:
            logger.error("Error deleting backup file '%s': %s", backup.file_path, e)

    db.delete(backup)
    db.commit()
    return None
