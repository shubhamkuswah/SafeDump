from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session
from typing import List
from datetime import datetime
from app.database import get_db
from app.models import User, Backup, BackupProfile, Restore, RestoreStatus
from app.schemas import RestoreCreate, RestoreResponse, PaginatedResponse
from app.auth import get_current_user
from app.services.restore_service import restore_service

router = APIRouter()

def perform_restore_task(restore_id: int, db: Session):
    """Background task to perform the actual restore"""
    restore = db.query(Restore).filter(Restore.id == restore_id).first()
    if not restore:
        return
    
    backup = db.query(Backup).filter(Backup.id == restore.backup_id).first()
    if not backup:
        restore.status = RestoreStatus.FAILED
        restore.error_message = "Backup not found"
        db.commit()
        return
    
    profile = db.query(BackupProfile).filter(BackupProfile.id == backup.profile_id).first()
    if not profile:
        restore.status = RestoreStatus.FAILED
        restore.error_message = "Backup profile not found"
        db.commit()
        return
    
    try:
        restore.status = RestoreStatus.IN_PROGRESS
        restore.started_at = datetime.utcnow()
        db.commit()
        
        # Perform the restore
        restore_service.restore_backup(
            backup=backup,
            profile=profile,
            target_host=restore.target_host,
            target_port=restore.target_port,
            target_database=restore.target_database,
            target_username=restore.target_username,
            target_password=restore.target_password
        )
        
        # Update restore record
        restore.status = RestoreStatus.COMPLETED
        restore.completed_at = datetime.utcnow()
        db.commit()
        
    except Exception as e:
        restore.status = RestoreStatus.FAILED
        restore.error_message = str(e)
        restore.completed_at = datetime.utcnow()
        db.commit()

@router.post("/", response_model=RestoreResponse, status_code=status.HTTP_201_CREATED)
async def create_restore(
    restore_data: RestoreCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a new restore from a backup"""
    # Verify backup exists and belongs to user
    backup = db.query(Backup).join(BackupProfile).filter(
        Backup.id == restore_data.backup_id,
        BackupProfile.user_id == current_user.id
    ).first()
    
    if not backup:
        raise HTTPException(status_code=404, detail="Backup not found")
    
    if backup.status != "completed":
        raise HTTPException(
            status_code=400,
            detail="Cannot restore from an incomplete backup"
        )
    
    # Create restore record
    db_restore = Restore(
        backup_id=backup.id,
        status=RestoreStatus.PENDING,
        target_host=restore_data.target_host,
        target_port=restore_data.target_port,
        target_database=restore_data.target_database,
        target_username=restore_data.target_username,
        target_password=restore_data.target_password
    )
    db.add(db_restore)
    db.commit()
    db.refresh(db_restore)
    
    # Start restore in background
    background_tasks.add_task(perform_restore_task, db_restore.id, db)
    
    return db_restore

@router.get("/", response_model=PaginatedResponse[RestoreResponse])
async def list_restores(
    backup_id: int = None,
    limit: int = 25,
    offset: int = 0,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List all restores with pagination, optionally filtered by backup"""
    query = db.query(Restore).join(Backup).join(BackupProfile).filter(
        BackupProfile.user_id == current_user.id
    )
    
    if backup_id:
        query = query.filter(Restore.backup_id == backup_id)
    
    # Get total count
    total = query.count()
    
    # Apply pagination
    restores = query.order_by(Restore.created_at.desc()).limit(limit).offset(offset).all()
    
    # Convert to Pydantic models for proper serialization
    restore_responses = [RestoreResponse.model_validate(restore) for restore in restores]
    
    return PaginatedResponse(
        items=restore_responses,
        total=total,
        limit=limit,
        offset=offset
    )

@router.get("/{restore_id}", response_model=RestoreResponse)
async def get_restore(
    restore_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get a specific restore"""
    restore = db.query(Restore).join(Backup).join(BackupProfile).filter(
        Restore.id == restore_id,
        BackupProfile.user_id == current_user.id
    ).first()
    
    if not restore:
        raise HTTPException(status_code=404, detail="Restore not found")
    
    return restore
