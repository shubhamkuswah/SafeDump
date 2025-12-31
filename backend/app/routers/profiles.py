from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from app.models import User, BackupProfile
from app.schemas import BackupProfileCreate, BackupProfileResponse, BackupProfileUpdate
from app.auth import get_current_user, encrypt_password, decrypt_password

router = APIRouter()

@router.post("/", response_model=BackupProfileResponse, status_code=status.HTTP_201_CREATED)
async def create_profile(
    profile_data: BackupProfileCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    from app.services.scheduler_service import scheduler_service
    
    encrypted_pwd = encrypt_password(profile_data.password)
    
    db_profile = BackupProfile(
        user_id=current_user.id,
        name=profile_data.name,
        database_type=profile_data.database_type,
        host=profile_data.host,
        port=profile_data.port,
        database_name=profile_data.database_name,
        username=profile_data.username,
        encrypted_password=encrypted_pwd,
        schedule_cron=profile_data.schedule_cron,
        retention_days=profile_data.retention_days,
        compression=profile_data.compression,
        encryption=profile_data.encryption
    )
    db.add(db_profile)
    db.commit()
    db.refresh(db_profile)
    
    # Schedule backup if cron is provided
    if db_profile.schedule_cron:
        scheduler_service.add_scheduled_backup(db_profile.id, db_profile.schedule_cron)
    
    return db_profile

@router.get("/", response_model=List[BackupProfileResponse])
async def list_profiles(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    profiles = db.query(BackupProfile).filter(BackupProfile.user_id == current_user.id).all()
    return profiles

@router.get("/{profile_id}", response_model=BackupProfileResponse)
async def get_profile(
    profile_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id
    ).first()
    
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    
    return profile

@router.put("/{profile_id}", response_model=BackupProfileResponse)
async def update_profile(
    profile_id: int,
    profile_data: BackupProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    from app.services.scheduler_service import scheduler_service
    
    profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id
    ).first()
    
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    
    update_data = profile_data.dict(exclude_unset=True)
    
    # Encrypt password if provided
    if "password" in update_data:
        update_data["encrypted_password"] = encrypt_password(update_data.pop("password"))
    
    for key, value in update_data.items():
        setattr(profile, key, value)
    
    db.commit()
    db.refresh(profile)
    
    # Update scheduled backup if cron changed
    if "schedule_cron" in update_data:
        if profile.schedule_cron:
            scheduler_service.add_scheduled_backup(profile.id, profile.schedule_cron)
        else:
            scheduler_service.remove_scheduled_backup(profile.id)
    
    return profile

@router.delete("/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_profile(
    profile_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    from app.services.scheduler_service import scheduler_service
    
    profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id
    ).first()
    
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    
    # Remove scheduled backup
    scheduler_service.remove_scheduled_backup(profile_id)
    
    db.delete(profile)
    db.commit()
    return None
    
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    
    db.delete(profile)
    db.commit()
    return None
