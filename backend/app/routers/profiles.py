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

@router.post("/test-connection")
async def test_connection(
    profile_data: BackupProfileCreate,
    current_user: User = Depends(get_current_user)
):
    """Test database connection without saving the profile"""
    import subprocess
    
    try:
        if profile_data.database_type.lower() in ['postgres', 'postgresql']:
            # Test PostgreSQL connection
            env = {
                'PGPASSWORD': profile_data.password,
                'PGCONNECT_TIMEOUT': '5'
            }
            result = subprocess.run(
                [
                    'psql',
                    '-h', profile_data.host,
                    '-p', str(profile_data.port),
                    '-U', profile_data.username,
                    '-d', profile_data.database_name,
                    '-c', 'SELECT 1;'
                ],
                env=env,
                capture_output=True,
                text=True,
                timeout=10
            )
            
            if result.returncode == 0:
                return {"success": True, "message": "Connection successful"}
            else:
                return {
                    "success": False, 
                    "message": f"Connection failed: {result.stderr.strip()}"
                }
                
        elif profile_data.database_type.lower() in ['mysql', 'mariadb']:
            # Test MySQL/MariaDB connection
            result = subprocess.run(
                [
                    'mysql',
                    '-h', profile_data.host,
                    '-P', str(profile_data.port),
                    '-u', profile_data.username,
                    f'-p{profile_data.password}',
                    '--skip-ssl',
                    '-e', 'SELECT 1;',
                    profile_data.database_name
                ],
                capture_output=True,
                text=True,
                timeout=10
            )
            
            if result.returncode == 0:
                return {"success": True, "message": "Connection successful"}
            else:
                return {
                    "success": False,
                    "message": f"Connection failed: {result.stderr.strip()}"
                }
        else:
            return {
                "success": False,
                "message": f"Unsupported database type: {profile_data.database_type}"
            }
            
    except subprocess.TimeoutExpired:
        return {"success": False, "message": "Connection timeout after 10 seconds"}
    except Exception as e:
        return {"success": False, "message": f"Connection test error: {str(e)}"}

@router.post("/{profile_id}/clone", response_model=BackupProfileResponse, status_code=status.HTTP_201_CREATED)
async def clone_profile(
    profile_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Clone an existing backup profile"""
    from app.services.scheduler_service import scheduler_service
    
    # Get original profile
    original_profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id
    ).first()
    
    if not original_profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    
    # Create cloned profile with "(Copy)" suffix
    cloned_profile = BackupProfile(
        user_id=current_user.id,
        name=f"{original_profile.name} (Copy)",
        database_type=original_profile.database_type,
        host=original_profile.host,
        port=original_profile.port,
        database_name=original_profile.database_name,
        username=original_profile.username,
        encrypted_password=original_profile.encrypted_password,  # Reuse encrypted password
        schedule_cron=original_profile.schedule_cron,
        retention_days=original_profile.retention_days,
        compression=original_profile.compression,
        encryption=original_profile.encryption
    )
    
    db.add(cloned_profile)
    db.commit()
    db.refresh(cloned_profile)
    
    # Schedule backup if cron is provided
    if cloned_profile.schedule_cron:
        scheduler_service.add_scheduled_backup(cloned_profile.id, cloned_profile.schedule_cron)
    
    return cloned_profile

@router.post("/{profile_id}/pause")
async def pause_schedule(
    profile_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Pause scheduled backups for a profile"""
    from app.services.scheduler_service import scheduler_service
    
    profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id
    ).first()
    
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    
    if not profile.schedule_cron:
        raise HTTPException(status_code=400, detail="Profile has no schedule")
    
    profile.is_paused = True
    db.commit()
    
    # Remove the scheduled job
    scheduler_service.remove_scheduled_backup(profile_id)
    
    return {"message": "Schedule paused successfully", "is_paused": True}

@router.post("/{profile_id}/resume")
async def resume_schedule(
    profile_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Resume scheduled backups for a profile"""
    from app.services.scheduler_service import scheduler_service
    
    profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id
    ).first()
    
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    
    if not profile.schedule_cron:
        raise HTTPException(status_code=400, detail="Profile has no schedule")
    
    profile.is_paused = False
    db.commit()
    
    # Re-add the scheduled job
    scheduler_service.add_scheduled_backup(profile_id, profile.schedule_cron)
    
    return {"message": "Schedule resumed successfully", "is_paused": False}
