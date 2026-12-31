from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.auth import encrypt_password, enforce_scope, get_current_user
from app.config import settings
from app.database import get_db
from app.models import Backup, BackupProfile, BackupStatus, Restore, RestoreStatus, User
from app.schemas import PaginatedResponse, RestoreCreate, RestoreResponse
from app.services.audit_service import log_audit
from app.services.job_runner import execute_restore_job

router = APIRouter()


def perform_restore_task(restore_id: int) -> None:
    """Backward-compatible wrapper delegating to the shared job runner."""
    execute_restore_job(restore_id)


@router.post("", response_model=RestoreResponse, status_code=status.HTTP_201_CREATED)
async def create_restore(
    request: Request,
    restore_data: RestoreCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new restore job (picked up by the worker container or in-process in dev)."""
    enforce_scope(request, "restores:write")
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

    log_audit(
        db,
        action="restore.create",
        resource_type="restore",
        resource_id=db_restore.id,
        user=current_user,
        summary=f"Triggered restore #{db_restore.id} from backup #{backup.id} to '{restore_data.target_database}'",
        details={"backup_id": backup.id, "target_host": restore_data.target_host, "target_database": restore_data.target_database},
    )

    if settings.RUN_SCHEDULER_IN_API:
        background_tasks.add_task(execute_restore_job, db_restore.id)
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
