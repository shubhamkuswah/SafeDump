import logging
from datetime import datetime, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.models import BackupProfile, Backup, BackupStatus
from app.services.backup_service import backup_service

logger = logging.getLogger(__name__)

class SchedulerService:
    def __init__(self):
        self.scheduler = BackgroundScheduler()
        self.scheduler.start()
        logger.info("Scheduler service started")
    
    def load_scheduled_backups(self):
        """Load all profiles with cron schedules and register them (excluding paused ones)"""
        db = SessionLocal()
        try:
            profiles = db.query(BackupProfile).filter(
                BackupProfile.schedule_cron.isnot(None),
                BackupProfile.schedule_cron != "",
                BackupProfile.is_paused == False  # Only load non-paused profiles
            ).all()
            
            for profile in profiles:
                self.add_scheduled_backup(profile.id, profile.schedule_cron)
            
            logger.info(f"Loaded {len(profiles)} scheduled backup profiles")
        except Exception as e:
            logger.error(f"Error loading scheduled backups: {e}")
        finally:
            db.close()
    
    def add_scheduled_backup(self, profile_id: int, cron_expression: str):
        """Add or update a scheduled backup job"""
        job_id = f"backup_profile_{profile_id}"
        
        # Remove existing job if it exists
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)
        
        try:
            # Parse cron expression and add job
            trigger = CronTrigger.from_crontab(cron_expression)
            self.scheduler.add_job(
                func=self._run_scheduled_backup,
                trigger=trigger,
                args=[profile_id],
                id=job_id,
                name=f"Backup Profile {profile_id}",
                replace_existing=True
            )
            logger.info(f"Scheduled backup for profile {profile_id} with cron: {cron_expression}")
        except Exception as e:
            logger.error(f"Error scheduling backup for profile {profile_id}: {e}")
    
    def remove_scheduled_backup(self, profile_id: int):
        """Remove a scheduled backup job"""
        job_id = f"backup_profile_{profile_id}"
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)
            logger.info(f"Removed scheduled backup for profile {profile_id}")
    
    def _run_scheduled_backup(self, profile_id: int):
        """Execute a scheduled backup (called by scheduler)"""
        db = SessionLocal()
        try:
            logger.info(f"Running scheduled backup for profile {profile_id}")
            
            profile = db.query(BackupProfile).filter(BackupProfile.id == profile_id).first()
            if not profile:
                logger.error(f"Profile {profile_id} not found")
                return
            
            # Create backup record
            backup = Backup(
                profile_id=profile_id,
                status=BackupStatus.PENDING,
                started_at=datetime.utcnow()
            )
            db.add(backup)
            db.commit()
            db.refresh(backup)
            
            # Run backup in background
            backup_service.create_backup_sync(db, backup, profile)
            
            logger.info(f"Scheduled backup {backup.id} completed for profile {profile_id}")
        except Exception as e:
            logger.error(f"Error running scheduled backup for profile {profile_id}: {e}")
        finally:
            db.close()
    
    def cleanup_old_backups(self):
        """Delete old backups based on retention policies"""
        db = SessionLocal()
        try:
            profiles = db.query(BackupProfile).all()
            deleted_count = 0
            
            for profile in profiles:
                # Skip if keep forever (retention_days = 0)
                if profile.retention_days == 0:
                    continue
                
                # Calculate cutoff date
                cutoff_date = datetime.utcnow() - timedelta(days=profile.retention_days)
                
                # Find old completed backups
                old_backups = db.query(Backup).filter(
                    Backup.profile_id == profile.id,
                    Backup.status == BackupStatus.COMPLETED,
                    Backup.created_at < cutoff_date
                ).all()
                
                # Delete old backups
                for backup in old_backups:
                    try:
                        # Delete from storage
                        if backup.file_path:
                            from app.services.backup_service import storage_service
                            storage_service.delete_file(backup.file_path)
                        
                        # Delete from database
                        db.delete(backup)
                        deleted_count += 1
                        logger.info(f"Deleted old backup {backup.id} (created {backup.created_at})")
                    except Exception as e:
                        logger.error(f"Error deleting backup {backup.id}: {e}")
                
                db.commit()
            
            logger.info(f"Retention cleanup: deleted {deleted_count} old backups")
        except Exception as e:
            logger.error(f"Error during retention cleanup: {e}")
        finally:
            db.close()
    
    def start_retention_cleanup_job(self):
        """Start daily retention cleanup job"""
        # Run daily at 3 AM
        self.scheduler.add_job(
            func=self.cleanup_old_backups,
            trigger=CronTrigger(hour=3, minute=0),
            id="retention_cleanup",
            name="Retention Cleanup",
            replace_existing=True
        )
        logger.info("Started retention cleanup job (daily at 3 AM)")
    
    def shutdown(self):
        """Shutdown the scheduler"""
        self.scheduler.shutdown()
        logger.info("Scheduler service stopped")

# Global scheduler instance
scheduler_service = SchedulerService()
