"""
PostgreSQL-safe background job runner shared by `app.worker` and single-process dev mode.

Uses `SELECT ... FOR UPDATE SKIP LOCKED` on PostgreSQL so multiple workers can poll
concurrently without ever double-executing a backup or restore job.
"""
import json
import logging
from datetime import datetime, timezone
from typing import Optional

from app.auth import decrypt_password
from app.database import SessionLocal
from app.models import Backup, BackupProfile, BackupStatus, Restore, RestoreStatus
from app.services.alert_service import alert_service
from app.services.audit_service import log_audit
from app.services.backup_service import backup_service
from app.services.heartbeat_service import send_heartbeat_ping
from app.services.restore_service import restore_service

logger = logging.getLogger(__name__)


def claim_next_pending_backup(db) -> Optional[int]:
    """Atomically claim the oldest pending backup and transition it to IN_PROGRESS."""
    query = db.query(Backup).filter(Backup.status == BackupStatus.PENDING).order_by(Backup.id.asc())
    if db.bind and db.bind.dialect.name == "postgresql":
        query = query.with_for_update(skip_locked=True)

    backup = query.first()
    if not backup:
        return None

    backup.status = BackupStatus.IN_PROGRESS
    backup.started_at = datetime.now(timezone.utc)
    db.commit()
    return backup.id


def claim_next_pending_restore(db) -> Optional[int]:
    """Atomically claim the oldest pending restore and transition it to IN_PROGRESS."""
    query = db.query(Restore).filter(Restore.status == RestoreStatus.PENDING).order_by(Restore.id.asc())
    if db.bind and db.bind.dialect.name == "postgresql":
        query = query.with_for_update(skip_locked=True)

    restore = query.first()
    if not restore:
        return None

    restore.status = RestoreStatus.IN_PROGRESS
    restore.started_at = datetime.now(timezone.utc)
    db.commit()
    return restore.id


def execute_backup_job(backup_id: int) -> None:
    """Execute a backup job by ID using its own DB session."""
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
            if backup.status != BackupStatus.IN_PROGRESS:
                backup.status = BackupStatus.IN_PROGRESS
                backup.started_at = datetime.now(timezone.utc)
                db.commit()

            meta = backup_service.create_backup_with_metadata(profile, backup_id, db=db)

            backup.status = BackupStatus.COMPLETED
            backup.file_path = meta["file_path"]
            backup.file_size = meta["file_size"]
            backup.checksum = meta["checksum"]
            backup.storage_destination_id = meta["storage_destination_id"]
            backup.replica_destination_id = meta["replica_destination_id"]
            backup.replica_file_path = meta["replica_file_path"]
            backup.replica_status = meta["replica_status"]
            backup.replica_error = meta["replica_error"]
            backup.object_lock_until = meta["object_lock_until"]
            backup.object_lock_mode = meta["object_lock_mode"]
            backup.completed_at = datetime.now(timezone.utc)
            db.commit()

            if meta["replica_status"] == "failed":
                alert_service.send_user_alert(
                    db=db,
                    user_id=profile.user_id,
                    event_kind="backup_failure",
                    title="Off-Site Replication Failed",
                    message=f"Primary backup #{backup_id} succeeded, but secondary mirror failed for '{profile.name}'.",
                    details={
                        "Profile": profile.name,
                        "Backup ID": str(backup_id),
                        "Error": str(meta["replica_error"] or "")[:400],
                    },
                )

            if getattr(profile, "auto_verify", True):
                restore_service.run_auto_verify(db, backup, profile)

            if profile.heartbeat_url_encrypted:
                try:
                    hb_url = decrypt_password(profile.heartbeat_url_encrypted)
                    send_heartbeat_ping(hb_url, success=True)
                except Exception as hb_exc:
                    logger.warning("Failed to decrypt/ping heartbeat for profile %d: %s", profile.id, hb_exc)
        except Exception as e:
            logger.exception("Backup %d failed", backup_id)
            backup.status = BackupStatus.FAILED
            backup.error_message = str(e)
            backup.completed_at = datetime.now(timezone.utc)
            db.commit()
            if profile.heartbeat_url_encrypted:
                try:
                    hb_url = decrypt_password(profile.heartbeat_url_encrypted)
                    send_heartbeat_ping(hb_url, success=False, error=str(e)[:200])
                except Exception as hb_exc:
                    logger.warning("Failed to decrypt/ping failure heartbeat for profile %d: %s", profile.id, hb_exc)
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


def execute_restore_job(restore_id: int) -> None:
    """Execute a restore job by ID using its own DB session and clear target_password afterward."""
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
            if restore.status != RestoreStatus.IN_PROGRESS:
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
                db=db,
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
            restore.target_password = None
            db.commit()
    finally:
        db.close()


def process_one_pending_job() -> bool:
    """
    Claim and execute one pending backup or restore job.
    Returns True if a job was processed, False if both queues were empty.
    """
    db = SessionLocal()
    try:
        backup_id = claim_next_pending_backup(db)
        if backup_id is None:
            restore_id = claim_next_pending_restore(db)
        else:
            restore_id = None
    finally:
        db.close()

    if backup_id is not None:
        logger.info("Worker picked up backup job #%d", backup_id)
        execute_backup_job(backup_id)
        return True

    if restore_id is not None:
        logger.info("Worker picked up restore job #%d", restore_id)
        execute_restore_job(restore_id)
        return True

    return False


def execute_scheduled_verify(profile_id: int) -> Optional[dict]:
    """
    Run scheduled dry-run verification (archive or live scratch-DB restore) against
    the latest completed backup for a profile. Logs an audit entry and alerts on failure.
    """
    db = SessionLocal()
    try:
        profile = db.query(BackupProfile).filter(BackupProfile.id == profile_id).first()
        if not profile or profile.is_paused:
            return None

        backup = (
            db.query(Backup)
            .filter(
                Backup.profile_id == profile.id,
                Backup.status == BackupStatus.COMPLETED,
            )
            .order_by(Backup.created_at.desc(), Backup.id.desc())
            .first()
        )
        if not backup:
            logger.info("No completed backup to verify for profile %d", profile_id)
            return None

        target = None
        if profile.verify_target_database and (
            profile.database_type.value == "sqlite" or profile.verify_target_host
        ):
            default_port = (
                5432
                if profile.database_type.value == "postgresql"
                else 27017
                if profile.database_type.value == "mongodb"
                else 6379
                if profile.database_type.value == "redis"
                else 0
                if profile.database_type.value == "sqlite"
                else 3306
            )
            target_pwd = (
                decrypt_password(profile.verify_target_password_encrypted)
                if profile.verify_target_password_encrypted
                else ""
            )
            target = {
                "target_host": profile.verify_target_host or "local",
                "target_port": profile.verify_target_port if profile.verify_target_port is not None else default_port,
                "target_database": profile.verify_target_database,
                "target_username": profile.verify_target_username or "",
                "target_password": target_pwd,
            }

        now = datetime.now(timezone.utc)
        try:
            result = restore_service.dry_run_restore(backup, profile, target=target, db=db)
            backup.dry_run_status = "passed" if result["passed"] else "failed"
            backup.dry_run_at = now
            backup.dry_run_details = json.dumps(result["summary"])
            if result["passed"] and result["checksum_verified"]:
                backup.verified_at = now
            db.commit()

            log_audit(
                db,
                action="backup.scheduled_verify",
                resource_type="backup",
                resource_id=backup.id,
                user_id=profile.user_id,
                username="scheduler",
                summary=(
                    f"Scheduled dry-run ({result['mode']}) "
                    f"{'passed' if result['passed'] else 'failed'} for backup #{backup.id} ('{profile.name}')"
                ),
                details={
                    "profile_id": profile.id,
                    "mode": result["mode"],
                    "passed": result["passed"],
                    "table_count": result.get("table_count"),
                },
            )

            if not result["passed"]:
                alert_service.send_user_alert(
                    db=db,
                    user_id=profile.user_id,
                    event_kind="verify_failure",
                    title="Scheduled Dry-Run Verification Failed",
                    message=f"Scheduled dry-run failed for backup #{backup.id} ('{profile.name}').",
                    details={
                        "Profile": profile.name,
                        "Backup ID": str(backup.id),
                        "Mode": result["mode"],
                        "Reason": result["message"][:500],
                    },
                )
            return result
        except Exception as exc:
            logger.exception("Scheduled dry-run verification failed for profile %d", profile_id)
            backup.dry_run_status = "failed"
            backup.dry_run_at = now
            backup.dry_run_details = json.dumps({"error": str(exc)[:500]})
            db.commit()
            log_audit(
                db,
                action="backup.scheduled_verify",
                resource_type="backup",
                resource_id=backup.id,
                user_id=profile.user_id,
                username="scheduler",
                summary=f"Scheduled dry-run errored for backup #{backup.id} ('{profile.name}'): {str(exc)[:180]}",
                details={"profile_id": profile.id, "passed": False, "error": str(exc)[:300]},
            )
            alert_service.send_user_alert(
                db=db,
                user_id=profile.user_id,
                event_kind="verify_failure",
                title="Scheduled Dry-Run Verification Failed",
                message=f"Scheduled dry-run errored for backup #{backup.id} ('{profile.name}').",
                details={
                    "Profile": profile.name,
                    "Backup ID": str(backup.id),
                    "Error": str(exc)[:500],
                },
            )
            return None
    finally:
        db.close()
