import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth import decrypt_password, encrypt_password, get_current_user
from app.database import SessionLocal, get_db
from app.models import Backup, BackupProfile, BackupStatus, Restore, RestoreStatus, User
from app.schemas import PaginatedResponse, RestoreCreate, RestoreResponse
from app.services.alert_service import alert_service
from app.services.restore_service import restore_service

logger = logging.getLogger(__name__)
router = APIRouter()


def perform_restore_task(restore_id: int) -> None:
    """Background task to perform the actual restore using its own DB session."""
    db = SessionLocal()
    try:
        restore = db.query(Restore).filter(Restore.id == restore_id).first()
        if not restore:
            return

        backup = db.query(Backup).filter(Backup.id == restore.backup_id).first()
        if not backup:
            restore.status = RestoreStatus.FAILED
            restore.error_message = "Backup not found"
            restore.target_password = None
            restore.completed_at = datetime.now(timezone.utc)
            db.commit()
            return

        profile = db.query(BackupProfile).filter(BackupProfile.id == backup.profile_id).first()
        if not profile:
            restore.status = RestoreStatus.FAILED
            restore.error_message = "Backup profile not found"
            restore.target_password = None
            restore.completed_at = datetime.now(timezone.utc)
            db.commit()
            return

        try:
            restore.status = RestoreStatus.IN_PROGRESS
            restore.started_at = datetime.now(timezone.utc)
            target_password = decrypt_password(restore.target_password or "")
            db.commit()

            restore_service.restore_backup(
                backup=backup,
                profile=profile,
                target_host=restore.target_host,
                target_port=restore.target_port,
                target_database=restore.target_database,
                target_username=restore.target_username,
                target_password=target_password,
                restore_id=restore.id,
            )

            restore.status = RestoreStatus.COMPLETED
            restore.completed_at = datetime.now(timezone.utc)
        except Exception as e:
            logger.exception("Restore %d failed", restore_id)
            restore.status = RestoreStatus.FAILED
            restore.error_message = str(e)
            restore.completed_at = datetime.now(timezone.utc)
            alert_service.send_user_alert(
                db=db,
                user_id=profile.user_id,
                event_kind="restore_failure",
                title="Restore Failed",
                message=f"Restore #{restore_id} failed for backup #{backup.id}.",
                details={
                    "Restore ID": str(restore_id),
                    "Backup ID": str(backup.id),
                    "Target": f"{restore.target_host}:{restore.target_port}/{restore.target_database}",
                    "Error": str(e)[:500],
                },
            )
        finally:
            # Never leave target database credentials persisted after restore finishes.
            restore.target_password = None
            db.commit()
    finally:
        db.close()


@router.post("", response_model=RestoreResponse, status_code=status.HTTP_201_CREATED)
async def create_restore(
    restore_data: RestoreCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new restore from a completed backup."""
    backup = db.query(Backup).join(BackupProfile).filter(
        Backup.id == restore_data.backup_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not backup:
        raise HTTPException(status_code=404, detail="Backup not found")

    if backup.status != BackupStatus.COMPLETED:
        raise HTTPException(
            status_code=400,
            detail="Cannot restore from an incomplete backup",
        )

    db_restore = Restore(
        backup_id=backup.id,
        status=RestoreStatus.PENDING,
        target_host=restore_data.target_host,
        target_port=restore_data.target_port,
        target_database=restore_data.target_database,
        target_username=restore_data.target_username,
        target_password=encrypt_password(restore_data.target_password),
    )
    db.add(db_restore)
    db.commit()
    db.refresh(db_restore)

    background_tasks.add_task(perform_restore_task, db_restore.id)
    return db_restore


@router.get("", response_model=PaginatedResponse[RestoreResponse])
async def list_restores(
    backup_id: Optional[int] = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List all restores with pagination, optionally filtered by backup."""
    query = db.query(Restore).join(Backup).join(BackupProfile).filter(
        BackupProfile.user_id == current_user.id
    )

    if backup_id is not None:
        query = query.filter(Restore.backup_id == backup_id)

    total = query.count()
    restores = query.order_by(Restore.created_at.desc()).limit(limit).offset(offset).all()
    restore_responses = [RestoreResponse.model_validate(r) for r in restores]

    return PaginatedResponse(
        items=restore_responses,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{restore_id}", response_model=RestoreResponse)
async def get_restore(
    restore_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get a specific restore."""
    restore = db.query(Restore).join(Backup).join(BackupProfile).filter(
        Restore.id == restore_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not restore:
        raise HTTPException(status_code=404, detail="Restore not found")
    return restore
