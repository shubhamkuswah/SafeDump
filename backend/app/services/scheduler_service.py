import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.database import SessionLocal
from app.models import Backup, BackupProfile, BackupStatus
from app.services.backup_service import backup_service, storage_service

logger = logging.getLogger(__name__)


class SchedulerService:
    def __init__(self):
        self.scheduler = BackgroundScheduler()
        self.scheduler.start()
        logger.info("Scheduler service started")

    def load_scheduled_backups(self):
        """Load all non-paused profiles with cron schedules and register them."""
        db = SessionLocal()
        try:
            profiles = db.query(BackupProfile).filter(
                BackupProfile.schedule_cron.isnot(None),
                BackupProfile.schedule_cron != "",
                BackupProfile.is_paused == False,  # noqa: E712
            ).all()

            for profile in profiles:
                self.add_scheduled_backup(profile.id, profile.schedule_cron)

            logger.info("Loaded %d scheduled backup profiles", len(profiles))
        except Exception as e:
            logger.error("Error loading scheduled backups: %s", e)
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
            logger.info("Scheduled backup for profile %d with cron: %s", profile_id, cron_expression)
        except Exception as e:
            logger.error("Error scheduling backup for profile %d: %s", profile_id, e)

    def remove_scheduled_backup(self, profile_id: int):
        """Remove a scheduled backup job."""
        job_id = f"backup_profile_{profile_id}"
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)
            logger.info("Removed scheduled backup for profile %d", profile_id)

    def _run_scheduled_backup(self, profile_id: int):
        """Execute a scheduled backup (called by APScheduler)."""
        db = SessionLocal()
        try:
            logger.info("Running scheduled backup for profile %d", profile_id)

            profile = db.query(BackupProfile).filter(BackupProfile.id == profile_id).first()
            if not profile:
                logger.error("Profile %d not found", profile_id)
                return

            if profile.is_paused:
                logger.info("Profile %d is paused; skipping scheduled backup", profile_id)
                return

            backup = Backup(
                profile_id=profile_id,
                status=BackupStatus.PENDING,
                started_at=datetime.now(timezone.utc),
            )
            db.add(backup)
            db.commit()
            db.refresh(backup)

            backup_service.create_backup_sync(db, backup, profile)
            logger.info("Scheduled backup %d completed for profile %d", backup.id, profile_id)
        except Exception as e:
            logger.error("Error running scheduled backup for profile %d: %s", profile_id, e)
        finally:
            db.close()

    def cleanup_old_backups(self):
        """Delete old completed backups based on profile retention policies."""
        db = SessionLocal()
        try:
            profiles = db.query(BackupProfile).all()
            deleted_count = 0

            for profile in profiles:
                if profile.retention_days == 0:
                    continue

                cutoff_date = datetime.now(timezone.utc) - timedelta(days=profile.retention_days)
                old_backups = db.query(Backup).filter(
                    Backup.profile_id == profile.id,
                    Backup.status == BackupStatus.COMPLETED,
                    Backup.created_at < cutoff_date,
                ).all()

                for backup in old_backups:
                    try:
                        if backup.file_path:
                            storage_service.delete_file(backup.file_path)
                        db.delete(backup)
                        deleted_count += 1
                        logger.info("Deleted old backup %d (created %s)", backup.id, backup.created_at)
                    except Exception as e:
                        logger.error("Error deleting backup %d: %s", backup.id, e)

                db.commit()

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
