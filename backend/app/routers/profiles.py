import logging
import os
import subprocess
from typing import List

from apscheduler.triggers.cron import CronTrigger
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth import decrypt_password, encrypt_password, enforce_scope, get_current_user
from app.config import settings
from app.database import get_db
from app.models import BackupProfile, DatabaseType, StorageDestination, User
from app.schemas import (
    BackupProfileCreate,
    BackupProfileResponse,
    BackupProfileUpdate,
    RetentionPreviewResponse,
    TestConnectionRequest,
)
from app.services.audit_service import log_audit
from app.services.heartbeat_service import mask_heartbeat_url, validate_heartbeat_url
from app.services.mongo_helper import test_mongo_connection
from app.services.pg_client import detect_pg_server_major_version, select_pg_binary
from app.services.redis_helper import test_redis_connection
from app.services.retention_service import get_retention_candidates
from app.services.sqlite_helper import test_sqlite_connection

logger = logging.getLogger(__name__)
router = APIRouter()


def _serialize_profile(profile: BackupProfile) -> BackupProfileResponse:
    resp = BackupProfileResponse.model_validate(profile)
    resp.verify_target_password_configured = bool(profile.verify_target_password_encrypted)
    resp.heartbeat_configured = bool(profile.heartbeat_url_encrypted)
    if profile.heartbeat_url_encrypted:
        try:
            resp.heartbeat_url_preview = mask_heartbeat_url(decrypt_password(profile.heartbeat_url_encrypted))
        except Exception:
            resp.heartbeat_url_preview = "configured"
    return resp


def _validate_destination_owner(db: Session, user_id: int, dest_id: int | None) -> None:
    if dest_id is None:
        return
    dest = (
        db.query(StorageDestination)
        .filter(StorageDestination.id == dest_id, StorageDestination.user_id == user_id)
        .first()
    )
    if not dest:
        raise HTTPException(status_code=404, detail=f"Storage destination #{dest_id} not found")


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
    request: Request,
    profile_data: BackupProfileCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_scope(request, "profiles:write")
    _validate_cron(profile_data.schedule_cron)
    _validate_cron(profile_data.verify_schedule_cron)
    _validate_destination_owner(db, current_user.id, profile_data.primary_destination_id)
    _validate_destination_owner(db, current_user.id, profile_data.secondary_destination_id)
    encrypted_pwd = encrypt_password(profile_data.password or "")
    verify_pwd_enc = (
        encrypt_password(profile_data.verify_target_password)
        if profile_data.verify_target_password
        else None
    )
    heartbeat_enc = None
    if profile_data.heartbeat_url and profile_data.heartbeat_url.strip():
        try:
            hb_url = validate_heartbeat_url(profile_data.heartbeat_url)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        heartbeat_enc = encrypt_password(hb_url)

    host = profile_data.host.strip() if profile_data.host else "local"
    port = profile_data.port
    if profile_data.database_type == DatabaseType.REDIS and port == 0:
        port = 6379
    elif profile_data.database_type == DatabaseType.SQLITE:
        host = "local"
        port = 0

    db_profile = BackupProfile(
        user_id=current_user.id,
        name=profile_data.name,
        database_type=profile_data.database_type,
        host=host,
        port=port,
        database_name=profile_data.database_name,
        username=profile_data.username or ("sqlite" if profile_data.database_type == DatabaseType.SQLITE else ""),
        encrypted_password=encrypted_pwd,
        schedule_cron=profile_data.schedule_cron or None,
        retention_days=profile_data.retention_days,
        compression=profile_data.compression,
        encryption=profile_data.encryption,
        auto_verify=profile_data.auto_verify,
        verify_schedule_cron=profile_data.verify_schedule_cron or None,
        verify_target_host=(profile_data.verify_target_host or "").strip() or None,
        verify_target_port=profile_data.verify_target_port,
        verify_target_database=(profile_data.verify_target_database or "").strip() or None,
        verify_target_username=(profile_data.verify_target_username or "").strip() or None,
        verify_target_password_encrypted=verify_pwd_enc,
        heartbeat_url_encrypted=heartbeat_enc,
        primary_destination_id=profile_data.primary_destination_id,
        secondary_destination_id=profile_data.secondary_destination_id,
    )
    db.add(db_profile)
    db.commit()
    db.refresh(db_profile)

    if settings.RUN_SCHEDULER_IN_API:
        from app.services.scheduler_service import scheduler_service

        if db_profile.schedule_cron:
            scheduler_service.add_scheduled_backup(db_profile.id, db_profile.schedule_cron)
        if db_profile.verify_schedule_cron:
            scheduler_service.add_scheduled_verify(db_profile.id, db_profile.verify_schedule_cron)

    log_audit(
        db,
        action="profile.create",
        resource_type="profile",
        resource_id=db_profile.id,
        user=current_user,
        summary=f"Created backup profile '{db_profile.name}' ({db_profile.database_type.value})",
        details={"database_type": db_profile.database_type.value, "encryption": db_profile.encryption},
    )

    return _serialize_profile(db_profile)


@router.get("", response_model=List[BackupProfileResponse])
async def list_profiles(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_scope(request, "profiles:read")
    profiles = db.query(BackupProfile).filter(BackupProfile.user_id == current_user.id).all()
    return [_serialize_profile(p) for p in profiles]


@router.get("/{profile_id}", response_model=BackupProfileResponse)
async def get_profile(
    request: Request,
    profile_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_scope(request, "profiles:read")
    profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return _serialize_profile(profile)


@router.put("/{profile_id}", response_model=BackupProfileResponse)
async def update_profile(
    request: Request,
    profile_id: int,
    profile_data: BackupProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_scope(request, "profiles:write")
    profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")

    update_data = profile_data.model_dump(exclude_unset=True)
    clear_verify_target = bool(update_data.pop("clear_verify_target", False))
    clear_heartbeat = bool(update_data.pop("clear_heartbeat", False))

    if "schedule_cron" in update_data:
        _validate_cron(update_data["schedule_cron"])
        update_data["schedule_cron"] = update_data["schedule_cron"] or None

    if "verify_schedule_cron" in update_data:
        _validate_cron(update_data["verify_schedule_cron"])
        update_data["verify_schedule_cron"] = update_data["verify_schedule_cron"] or None

    # Only update password if a non-empty value was supplied
    if "password" in update_data:
        raw_pwd = update_data.pop("password")
        if raw_pwd:
            update_data["encrypted_password"] = encrypt_password(raw_pwd)

    if clear_verify_target:
        update_data["verify_target_host"] = None
        update_data["verify_target_port"] = None
        update_data["verify_target_database"] = None
        update_data["verify_target_username"] = None
        update_data["verify_target_password_encrypted"] = None
        update_data.pop("verify_target_password", None)
    elif "verify_target_password" in update_data:
        raw_vpwd = update_data.pop("verify_target_password")
        if raw_vpwd:
            update_data["verify_target_password_encrypted"] = encrypt_password(raw_vpwd)

    if clear_heartbeat:
        update_data["heartbeat_url_encrypted"] = None
        update_data.pop("heartbeat_url", None)
    elif "heartbeat_url" in update_data:
        raw_hb = (update_data.pop("heartbeat_url") or "").strip()
        if raw_hb:
            try:
                hb_url = validate_heartbeat_url(raw_hb)
            except ValueError as exc:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
            update_data["heartbeat_url_encrypted"] = encrypt_password(hb_url)

    for key in ("verify_target_host", "verify_target_database", "verify_target_username"):
        if key in update_data and isinstance(update_data[key], str):
            update_data[key] = update_data[key].strip() or None

    for key in ("primary_destination_id", "secondary_destination_id"):
        if key in update_data:
            _validate_destination_owner(db, current_user.id, update_data[key])

    for key, value in update_data.items():
        setattr(profile, key, value)

    db.commit()
    db.refresh(profile)

    if settings.RUN_SCHEDULER_IN_API:
        from app.services.scheduler_service import scheduler_service

        if "schedule_cron" in update_data:
            if profile.schedule_cron and not profile.is_paused:
                scheduler_service.add_scheduled_backup(profile.id, profile.schedule_cron)
            else:
                scheduler_service.remove_scheduled_backup(profile.id)
        if "verify_schedule_cron" in update_data:
            if profile.verify_schedule_cron and not profile.is_paused:
                scheduler_service.add_scheduled_verify(profile.id, profile.verify_schedule_cron)
            else:
                scheduler_service.remove_scheduled_verify(profile.id)

    log_audit(
        db,
        action="profile.update",
        resource_type="profile",
        resource_id=profile.id,
        user=current_user,
        summary=f"Updated backup profile '{profile.name}'",
        details={"fields": sorted(k for k in update_data.keys() if "password" not in k)},
    )

    return _serialize_profile(profile)


@router.delete("/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_profile(
    request: Request,
    profile_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_scope(request, "profiles:write")
    from app.services.backup_service import get_storage_for_destination, is_backup_locked

    profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")

    locked = [b for b in profile.backups if is_backup_locked(b)]
    if locked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete profile while {len(locked)} backup(s) are protected by S3 Object Lock.",
        )

    if settings.RUN_SCHEDULER_IN_API:
        from app.services.scheduler_service import scheduler_service

        scheduler_service.remove_scheduled_backup(profile_id)
        scheduler_service.remove_scheduled_verify(profile_id)

    profile_name = profile.name
    backup_count = len(profile.backups)

    # Best-effort cleanup of stored dump files before cascade-deleting DB rows
    for backup in profile.backups:
        if backup.file_path:
            try:
                get_storage_for_destination(db, backup.storage_destination_id).delete_file(backup.file_path)
            except Exception as exc:
                logger.warning("Failed to delete object '%s' during profile delete: %s", backup.file_path, exc)
        if backup.replica_file_path and backup.replica_destination_id:
            try:
                get_storage_for_destination(db, backup.replica_destination_id).delete_file(backup.replica_file_path)
            except Exception as exc:
                logger.warning("Failed to delete replica '%s' during profile delete: %s", backup.replica_file_path, exc)

    db.delete(profile)
    db.commit()

    log_audit(
        db,
        action="profile.delete",
        resource_type="profile",
        resource_id=profile_id,
        user=current_user,
        summary=f"Deleted backup profile '{profile_name}' ({backup_count} backup(s) removed)",
    )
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

        if profile_data.database_type == DatabaseType.REDIS:
            return test_redis_connection(
                profile_data.host,
                profile_data.port or 6379,
                profile_data.database_name,
                username=profile_data.username or "",
                password=password or "",
            )

        if profile_data.database_type == DatabaseType.SQLITE:
            return test_sqlite_connection(profile_data.database_name)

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
        verify_schedule_cron=original.verify_schedule_cron,
        verify_target_host=original.verify_target_host,
        verify_target_port=original.verify_target_port,
        verify_target_database=original.verify_target_database,
        verify_target_username=original.verify_target_username,
        verify_target_password_encrypted=original.verify_target_password_encrypted,
        is_paused=bool(original.schedule_cron or original.verify_schedule_cron),
    )
    db.add(cloned)
    db.commit()
    db.refresh(cloned)

    log_audit(
        db,
        action="profile.clone",
        resource_type="profile",
        resource_id=cloned.id,
        user=current_user,
        summary=f"Cloned backup profile '{original.name}' to '{cloned.name}'",
    )
    return _serialize_profile(cloned)


@router.get("/{profile_id}/retention-preview", response_model=RetentionPreviewResponse)
async def profile_retention_preview(
    profile_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Preview which backups would be removed by retention cleanup for this profile."""
    profile = db.query(BackupProfile).filter(
        BackupProfile.id == profile_id,
        BackupProfile.user_id == current_user.id,
    ).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return get_retention_candidates(db, user_id=current_user.id, profile_id=profile_id)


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
    if not profile.schedule_cron and not profile.verify_schedule_cron:
        raise HTTPException(status_code=400, detail="Profile has no schedule")

    profile.is_paused = True
    db.commit()
    if settings.RUN_SCHEDULER_IN_API:
        from app.services.scheduler_service import scheduler_service

        scheduler_service.remove_scheduled_backup(profile_id)
        scheduler_service.remove_scheduled_verify(profile_id)
    log_audit(
        db,
        action="profile.pause",
        resource_type="profile",
        resource_id=profile_id,
        user=current_user,
        summary=f"Paused schedule for profile '{profile.name}'",
    )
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
    if not profile.schedule_cron and not profile.verify_schedule_cron:
        raise HTTPException(status_code=400, detail="Profile has no schedule")

    profile.is_paused = False
    db.commit()
    if settings.RUN_SCHEDULER_IN_API:
        from app.services.scheduler_service import scheduler_service

        if profile.schedule_cron:
            scheduler_service.add_scheduled_backup(profile_id, profile.schedule_cron)
        if profile.verify_schedule_cron:
            scheduler_service.add_scheduled_verify(profile_id, profile.verify_schedule_cron)
    log_audit(
        db,
        action="profile.resume",
        resource_type="profile",
        resource_id=profile_id,
        user=current_user,
        summary=f"Resumed schedule for profile '{profile.name}'",
    )
    return {"message": "Schedule resumed successfully", "is_paused": False}
