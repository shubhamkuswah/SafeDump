from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from typing import List
from datetime import datetime
import io
from app.database import get_db
from app.models import User, Backup, BackupProfile, BackupStatus
from app.schemas import BackupCreate, BackupResponse, PaginatedResponse
from app.auth import get_current_user
from app.services.backup_service import backup_service
from app.config import settings

router = APIRouter()

def perform_backup_task(backup_id: int, db: Session):
    """Background task to perform the actual backup"""
    backup = db.query(Backup).filter(Backup.id == backup_id).first()
    if not backup:
        return
    
    profile = db.query(BackupProfile).filter(BackupProfile.id == backup.profile_id).first()
    if not profile:
        backup.status = BackupStatus.FAILED
        backup.error_message = "Backup profile not found"
        db.commit()
        return
    
    try:
        backup.status = BackupStatus.IN_PROGRESS
        backup.started_at = datetime.utcnow()
        db.commit()
        
        # Perform the backup
        s3_path, file_size = backup_service.create_backup(profile, backup_id)
        
        # Update backup record
        backup.status = BackupStatus.COMPLETED
        backup.file_path = s3_path
        backup.file_size = file_size
        backup.completed_at = datetime.utcnow()
        db.commit()
        
    except Exception as e:
        backup.status = BackupStatus.FAILED
        backup.error_message = str(e)
        backup.completed_at = datetime.utcnow()
        db.commit()

@router.post("/", response_model=BackupResponse, status_code=status.HTTP_201_CREATED)
async def create_backup(
    backup_data: BackupCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a new backup for a profile"""
    # Verify profile exists and belongs to user
    profile = db.query(BackupProfile).filter(
        BackupProfile.id == backup_data.profile_id,
        BackupProfile.user_id == current_user.id
    ).first()
    
    if not profile:
        raise HTTPException(status_code=404, detail="Backup profile not found")
    
    # Create backup record
    db_backup = Backup(
        profile_id=profile.id,
        status=BackupStatus.PENDING
    )
    db.add(db_backup)
    db.commit()
    db.refresh(db_backup)
    
    # Start backup in background
    background_tasks.add_task(perform_backup_task, db_backup.id, db)
    
    return db_backup

@router.get("/", response_model=PaginatedResponse[BackupResponse])
async def list_backups(
    profile_id: int = None,
    limit: int = 25,
    offset: int = 0,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List all backups with pagination, optionally filtered by profile"""
    query = db.query(Backup).join(BackupProfile).filter(
        BackupProfile.user_id == current_user.id
    )
    
    if profile_id:
        query = query.filter(Backup.profile_id == profile_id)
    
    # Get total count
    total = query.count()
    
    # Apply pagination
    backups = query.order_by(Backup.created_at.desc()).limit(limit).offset(offset).all()
    
    # Convert to Pydantic models for proper serialization
    backup_responses = [BackupResponse.model_validate(backup) for backup in backups]
    
    return PaginatedResponse(
        items=backup_responses,
        total=total,
        limit=limit,
        offset=offset
    )

@router.get("/{backup_id}", response_model=BackupResponse)
async def get_backup(
    backup_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get a specific backup"""
    backup = db.query(Backup).join(BackupProfile).filter(
        Backup.id == backup_id,
        BackupProfile.user_id == current_user.id
    ).first()
    
    if not backup:
        raise HTTPException(status_code=404, detail="Backup not found")
    
    return backup

@router.get("/{backup_id}/download")
async def download_backup(
    backup_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Download a backup file by proxying through the API"""
    backup = db.query(Backup).join(BackupProfile).filter(
        Backup.id == backup_id,
        BackupProfile.user_id == current_user.id
    ).first()
    
    if not backup:
        raise HTTPException(status_code=404, detail="Backup not found")
    
    if backup.status != BackupStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Backup is not completed")
    
    if not backup.file_path:
        raise HTTPException(status_code=404, detail="Backup file not found")
    
    try:
        # Download file from MinIO to memory
        response = backup_service.storage.client.get_object(
            settings.MINIO_BUCKET,
            backup.file_path
        )
        
        # Get filename from path
        filename = backup.file_path.split('/')[-1]
        
        # Stream the file to the client
        return StreamingResponse(
            io.BytesIO(response.read()),
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f"attachment; filename={filename}"
            }
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to download backup: {str(e)}")

@router.patch("/{backup_id}/notes")
async def update_backup_notes(
    backup_id: int,
    notes: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update backup notes"""
    backup = db.query(Backup).join(BackupProfile).filter(
        Backup.id == backup_id,
        BackupProfile.user_id == current_user.id
    ).first()
    
    if not backup:
        raise HTTPException(status_code=404, detail="Backup not found")
    
    backup.notes = notes
    db.commit()
    db.refresh(backup)
    return backup

@router.delete("/{backup_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_backup(
    backup_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete a backup"""
    backup = db.query(Backup).join(BackupProfile).filter(
        Backup.id == backup_id,
        BackupProfile.user_id == current_user.id
    ).first()
    
    if not backup:
        raise HTTPException(status_code=404, detail="Backup not found")
    
    # Delete from storage if file exists
    if backup.file_path:
        try:
            backup_service.storage.delete_file(backup.file_path)
        except Exception as e:
            print(f"Error deleting backup file: {e}")
    
    db.delete(backup)
    db.commit()
    return None
