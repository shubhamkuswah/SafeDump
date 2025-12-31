"""
Database migration utilities
"""
import logging
from sqlalchemy import text
from app.database import engine

logger = logging.getLogger(__name__)

def run_migrations():
    """Run pending database migrations"""
    with engine.connect() as conn:
        # Add is_paused column if it doesn't exist
        try:
            conn.execute(text("""
                ALTER TABLE backup_profiles 
                ADD COLUMN IF NOT EXISTS is_paused BOOLEAN DEFAULT FALSE;
            """))
            conn.commit()
            logger.info("Migration: Added is_paused column to backup_profiles")
        except Exception as e:
            logger.warning(f"Migration already applied or error: {e}")
        
        # Add notes column to backups if it doesn't exist
        try:
            conn.execute(text("""
                ALTER TABLE backups 
                ADD COLUMN IF NOT EXISTS notes TEXT;
            """))
            conn.commit()
            logger.info("Migration: Added notes column to backups")
        except Exception as e:
            logger.warning(f"Migration already applied or error: {e}")
