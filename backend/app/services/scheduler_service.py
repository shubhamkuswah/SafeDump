import logging
from typing import Dict

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.database import SessionLocal
from app.models import Backup, BackupProfile, BackupStatus
from app.services.audit_service import log_audit
from app.services.backup_service import get_storage_for_destination
from app.services.retention_service import get_retention_candidates

logger = logging.getLogger(__name__)


class SchedulerService:
    def __init__(self):
        self.scheduler = BackgroundScheduler()
        self.scheduler.start()
        self._active_crons: Dict[int, str] = {}
        self._active_verify_crons: Dict[int, str] = {}
        logger.info("Scheduler service started")

    def load_scheduled_backups(self):
        """Load all non-paused profiles with backup or verify cron schedules."""
        self.sync_scheduled_backups()

    def sync_scheduled_backups(self):
        """
        Reconcile APScheduler cron jobs (backups + scheduled dry-run verifies) with Postgres.
        Allows API containers to update schedules purely via DB without IPC.
        """
        db = SessionLocal()
        try:
            profiles = db.query(BackupProfile).filter(
                BackupProfile.is_paused == False,  # noqa: E712
            ).all()

            desired: Dict[int, str] = {}
            desired_verify: Dict[int, str] = {}
            for p in profiles:
                if p.schedule_cron and p.schedule_cron.strip():
                    desired[p.id] = p.schedule_cron.strip()
                if getattr(p, "verify_schedule_cron", None) and p.verify_schedule_cron.strip():
                    desired_verify[p.id] = p.verify_schedule_cron.strip()

            for existing_id in list(self._active_crons.keys()):
                if existing_id not in desired:
                    self.remove_scheduled_backup(existing_id)
            for profile_id, cron_expr in desired.items():
                if self._active_crons.get(profile_id) != cron_expr:
                    self.add_scheduled_backup(profile_id, cron_expr)

            for existing_id in list(self._active_verify_crons.keys()):
                if existing_id not in desired_verify:
                    self.remove_scheduled_verify(existing_id)
            for profile_id, cron_expr in desired_verify.items():
                if self._active_verify_crons.get(profile_id) != cron_expr:
                    self.add_scheduled_verify(profile_id, cron_expr)
        except Exception as e:
            logger.error("Error syncing scheduled jobs: %s", e)
        finally:
            db.close()

    def add_scheduled_backup(self, profile_id: int, cron_expression: str):
        """Add or update a scheduled backup job."""
        job_id = f"backup_profile_{profile_id}"

        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)

        try:
            trigger = CronTrigger.from_crontab(cron_expression)
            self.scheduler.add_job(
                func=self._run_scheduled_backup,
                trigger=trigger,
                args=[profile_id],
                id=job_id,
                name=f"Backup Profile {profile_id}",
                replace_existing=True,
            )
            self._active_crons[profile_id] = cron_expression
            logger.info("Scheduled backup for profile %d with cron: %s", profile_id, cron_expression)
        except Exception as e:
            logger.error("Error scheduling backup for profile %d: %s", profile_id, e)

    def remove_scheduled_backup(self, profile_id: int):
        """Remove a scheduled backup job."""
        job_id = f"backup_profile_{profile_id}"
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)
            logger.info("Removed scheduled backup for profile %d", profile_id)
        self._active_crons.pop(profile_id, None)

    def add_scheduled_verify(self, profile_id: int, cron_expression: str):
        """Add or update a scheduled dry-run verification job for a profile."""
        job_id = f"verify_profile_{profile_id}"

        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)

        try:
            trigger = CronTrigger.from_crontab(cron_expression)
            self.scheduler.add_job(
                func=self._run_scheduled_verify,
                trigger=trigger,
                args=[profile_id],
                id=job_id,
                name=f"Verify Profile {profile_id}",
                replace_existing=True,
            )
            self._active_verify_crons[profile_id] = cron_expression
            logger.info("Scheduled dry-run verify for profile %d with cron: %s", profile_id, cron_expression)
        except Exception as e:
            logger.error("Error scheduling dry-run verify for profile %d: %s", profile_id, e)

    def remove_scheduled_verify(self, profile_id: int):
        """Remove a scheduled dry-run verification job."""
        job_id = f"verify_profile_{profile_id}"
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)
            logger.info("Removed scheduled dry-run verify for profile %d", profile_id)
        self._active_verify_crons.pop(profile_id, None)

    def _run_scheduled_backup(self, profile_id: int):
        """Enqueue a scheduled backup job for workers to pick up."""
        db = SessionLocal()
        try:
            profile = db.query(BackupProfile).filter(BackupProfile.id == profile_id).first()
            if not profile:
                logger.error("Scheduled profile %d not found", profile_id)
                return
            if profile.is_paused:
                logger.info("Profile %d is paused; skipping scheduled backup", profile_id)
                return

            backup = Backup(
                profile_id=profile_id,
                status=BackupStatus.PENDING,
            )
            db.add(backup)
            db.commit()
            db.refresh(backup)
            logger.info("Enqueued scheduled backup #%d for profile %d", backup.id, profile_id)
        except Exception as e:
            logger.error("Error enqueuing scheduled backup for profile %d: %s", profile_id, e)
        finally:
            db.close()

    def _run_scheduled_verify(self, profile_id: int):
        """Run scheduled dry-run verification on the latest completed backup for a profile."""
        from app.services.job_runner import execute_scheduled_verify

        execute_scheduled_verify(profile_id)

    def cleanup_old_backups(self):
        """Delete old completed backups based on profile retention policies."""
        db = SessionLocal()
        try:
            preview = get_retention_candidates(db)
            deleted_count = 0

            for prof_info in preview["profiles"]:
                if not prof_info["candidates"]:
                    continue
                profile = db.query(BackupProfile).filter(BackupProfile.id == prof_info["profile_id"]).first()
                if not profile:
                    continue
                prof_deleted = 0
                prof_bytes = 0
                for cand in prof_info["candidates"]:
                    backup = db.query(Backup).filter(Backup.id == cand["id"]).first()
                    if not backup:
                        continue
                    try:
                        if backup.file_path:
                            get_storage_for_destination(db, backup.storage_destination_id).delete_file(backup.file_path)
                        if backup.replica_file_path and backup.replica_destination_id:
                            get_storage_for_destination(db, backup.replica_destination_id).delete_file(backup.replica_file_path)
                        prof_bytes += int(backup.file_size or 0)
                        db.delete(backup)
                        deleted_count += 1
                        prof_deleted += 1
                        logger.info("Deleted old backup %d (created %s)", backup.id, backup.created_at)
                    except Exception as e:
                        logger.error("Error deleting backup %d: %s", backup.id, e)
                db.commit()

                if prof_deleted > 0:
                    log_audit(
                        db,
                        action="retention.cleanup",
                        resource_type="retention",
                        resource_id=profile.id,
                        user_id=profile.user_id,
                        username="scheduler",
                        summary=(
                            f"Retention cleanup deleted {prof_deleted} backup(s) for "
                            f"'{profile.name}' ({prof_bytes} bytes freed)"
                        ),
                        details={
                            "profile_id": profile.id,
                            "retention_days": profile.retention_days,
                            "deleted_count": prof_deleted,
                            "freed_bytes": prof_bytes,
                        },
                    )

            logger.info("Retention cleanup: deleted %d old backups", deleted_count)
        except Exception as e:
            logger.error("Error during retention cleanup: %s", e)
        finally:
            db.close()

    def start_retention_cleanup_job(self):
        """Start daily retention cleanup job."""
        self.scheduler.add_job(
            func=self.cleanup_old_backups,
            trigger=CronTrigger(hour=3, minute=0),
            id="retention_cleanup",
            name="Retention Cleanup",
            replace_existing=True,
        )
        logger.info("Started retention cleanup job (daily at 3 AM)")

    def shutdown(self):
        """Shutdown the scheduler safely."""
        if self.scheduler.running:
            self.scheduler.shutdown()
            logger.info("Scheduler service stopped")


scheduler_service = SchedulerService()
