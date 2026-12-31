import logging
import os
import subprocess
from typing import List

from apscheduler.triggers.cron import CronTrigger
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import decrypt_password, encrypt_password, get_current_user
from app.config import settings
from app.database import get_db
from app.models import BackupProfile, DatabaseType, User
from app.schemas import (
    BackupProfileCreate,
    BackupProfileResponse,
    BackupProfileUpdate,
    TestConnectionRequest,
)
from app.services.mongo_helper import test_mongo_connection
from app.services.pg_client import detect_pg_server_major_version, select_pg_binary

logger = logging.getLogger(__name__)
router = APIRouter()


def _validate_cron(cron_expression: str | None) -> None:
    if not cron_expression:
        return
    try:
        CronTrigger.from_crontab(cron_expression)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid cron expression: {exc}",
        ) from exc


@router.post("", response_model=BackupProfileResponse, status_code=status.HTTP_201_CREATED)
async def create_profile(
    profile_data: BackupProfileCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _validate_cron(profile_data.schedule_cron)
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
        schedule_cron=profile_data.schedule_cron or None,
        retention_days=profile_data.retention_days,
        compression=profile_data.compression,
        encryption=profile_data.encryption,
        auto_verify=profile_data.auto_verify,
    )
    db.add(db_profile)
    db.commit()
    db.refresh(db_profile)

    if settings.RUN_SCHEDULER_IN_API and db_profile.schedule_cron:
        from app.services.scheduler_service import scheduler_service

        scheduler_service.add_scheduled_backup(db_profile.id, db_profile.schedule_cron)

    return db_profile


@router.get("", response_model=List[BackupProfileResponse])
async def list_profiles(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(BackupProfile).filter(BackupProfile.user_id == current_user.id).all()


@router.get("/{profile_id}", response_model=BackupProfileResponse)
async def get_profile(
    profile_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile


@router.put("/{profile_id}", response_model=BackupProfileResponse)
async def update_profile(
    profile_id: int,
    profile_data: BackupProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")

    update_data = profile_data.model_dump(exclude_unset=True)

    if "schedule_cron" in update_data:
        _validate_cron(update_data["schedule_cron"])
        update_data["schedule_cron"] = update_data["schedule_cron"] or None

    # Only update password if a non-empty value was supplied
    if "password" in update_data:
        raw_pwd = update_data.pop("password")
        if raw_pwd:
            update_data["encrypted_password"] = encrypt_password(raw_pwd)

    for key, value in update_data.items():
        setattr(profile, key, value)

    db.commit()
    db.refresh(profile)

    if settings.RUN_SCHEDULER_IN_API and "schedule_cron" in update_data:
        from app.services.scheduler_service import scheduler_service

        if profile.schedule_cron and not profile.is_paused:
            scheduler_service.add_scheduled_backup(profile.id, profile.schedule_cron)
        else:
            scheduler_service.remove_scheduled_backup(profile.id)

    return profile


@router.delete("/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_profile(
    profile_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.services.backup_service import storage_service

    profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")

    if settings.RUN_SCHEDULER_IN_API:
        from app.services.scheduler_service import scheduler_service

        scheduler_service.remove_scheduled_backup(profile_id)

    # Best-effort cleanup of stored dump files before cascade-deleting DB rows
    for backup in profile.backups:
        if backup.file_path:
            try:
                storage_service.delete_file(backup.file_path)
            except Exception as exc:
                logger.warning("Failed to delete object '%s' during profile delete: %s", backup.file_path, exc)

    db.delete(profile)
    db.commit()
    return None


@router.post("/test-connection")
async def test_connection(
    profile_data: TestConnectionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Test database connection without saving the profile."""
    password = profile_data.password
    if not password and profile_data.profile_id is not None:
        existing = db.query(BackupProfile).filter(
            BackupProfile.id == profile_data.profile_id,
            BackupProfile.user_id == current_user.id,
        ).first()
        if not existing:
            raise HTTPException(status_code=404, detail="Profile not found")
        password = decrypt_password(existing.encrypted_password)

    if password is None:
        return {"success": False, "message": "Password is required to test the connection."}

    try:
        if profile_data.database_type == DatabaseType.POSTGRESQL:
            psql_bin = select_pg_binary("psql")
            env = os.environ.copy()
            env["PGPASSWORD"] = password
            env["PGCONNECT_TIMEOUT"] = "5"
            result = subprocess.run(
                [
                    psql_bin,
                    "-h", profile_data.host,
                    "-p", str(profile_data.port),
                    "-U", profile_data.username,
                    "-d", profile_data.database_name,
                    "-c", "SELECT 1;",
                ],
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                server_major, server_ver = detect_pg_server_major_version(
                    profile_data.host,
                    profile_data.port,
                    profile_data.database_name,
                    profile_data.username,
                    password,
                )
                chosen_dump = select_pg_binary("pg_dump", server_major)
                ver_label = f"PostgreSQL {server_ver}" if server_ver else "PostgreSQL"
                if os.path.isabs(chosen_dump):
                    client_ver = os.path.basename(os.path.dirname(os.path.dirname(chosen_dump)))
                    client_label = f"pg_dump {client_ver}"
                else:
                    client_label = f"{chosen_dump} (PATH)"
                return {
                    "success": True,
                    "message": f"Connection successful ({ver_label} · using {client_label})",
                    "server_version": server_ver,
                    "selected_client": chosen_dump,
                }
            return {"success": False, "message": f"Connection failed: {result.stderr.strip()}"}

        if profile_data.database_type in (DatabaseType.MYSQL, DatabaseType.MARIADB):
            env = os.environ.copy()
            env["MYSQL_PWD"] = password
            cmd = [
                "mysql",
                "-h", profile_data.host,
                "-P", str(profile_data.port),
                "-u", profile_data.username,
            ]
            if not settings.MYSQL_SSL:
                cmd.append("--skip-ssl")
            cmd.extend(["-e", "SELECT 1;", profile_data.database_name])

            result = subprocess.run(
                cmd,
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                return {"success": True, "message": "Connection successful"}
            return {"success": False, "message": f"Connection failed: {result.stderr.strip()}"}

        if profile_data.database_type == DatabaseType.MONGODB:
            return test_mongo_connection(
                profile_data.host,
                profile_data.port,
                profile_data.database_name,
                profile_data.username,
                password,
            )

        return {"success": False, "message": f"Unsupported database type: {profile_data.database_type}"}
    except subprocess.TimeoutExpired:
        return {"success": False, "message": "Connection timeout after 10 seconds"}
    except Exception as e:
        return {"success": False, "message": f"Connection test error: {e}"}


@router.post("/{profile_id}/clone", response_model=BackupProfileResponse, status_code=status.HTTP_201_CREATED)
async def clone_profile(
    profile_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Clone an existing backup profile (starts paused to avoid duplicate scheduled runs)."""
    original = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not original:
        raise HTTPException(status_code=404, detail="Profile not found")

    cloned = BackupProfile(
        user_id=current_user.id,
        name=f"{original.name} (Copy)",
        database_type=original.database_type,
        host=original.host,
        port=original.port,
        database_name=original.database_name,
        username=original.username,
        encrypted_password=original.encrypted_password,
        schedule_cron=original.schedule_cron,
        retention_days=original.retention_days,
        compression=original.compression,
        encryption=original.encryption,
        auto_verify=original.auto_verify,
        is_paused=bool(original.schedule_cron),
    )
    db.add(cloned)
    db.commit()
    db.refresh(cloned)
    return cloned


@router.post("/{profile_id}/pause")
async def pause_schedule(
    profile_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Pause scheduled backups for a profile."""
    profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    if not profile.schedule_cron:
        raise HTTPException(status_code=400, detail="Profile has no schedule")

    profile.is_paused = True
    db.commit()
    if settings.RUN_SCHEDULER_IN_API:
        from app.services.scheduler_service import scheduler_service

        scheduler_service.remove_scheduled_backup(profile_id)
    return {"message": "Schedule paused successfully", "is_paused": True}


@router.post("/{profile_id}/resume")
async def resume_schedule(
    profile_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Resume scheduled backups for a profile."""
    profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    if not profile.schedule_cron:
        raise HTTPException(status_code=400, detail="Profile has no schedule")

    profile.is_paused = False
    db.commit()
    if settings.RUN_SCHEDULER_IN_API:
        from app.services.scheduler_service import scheduler_service

        scheduler_service.add_scheduled_backup(profile_id, profile.schedule_cron)
    return {"message": "Schedule resumed successfully", "is_paused": False}
