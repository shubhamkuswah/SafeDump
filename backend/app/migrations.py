"""
Lightweight startup migrations for existing installations.
For versioned schema changes, prefer Alembic (`alembic upgrade head`).
"""
import logging

from sqlalchemy import text

from app.database import engine

logger = logging.getLogger(__name__)


def run_migrations():
    """Apply idempotent column additions/updates for backwards compatibility."""
    if engine.dialect.name != "postgresql":
        return

    statements = [
        """
        ALTER TABLE backup_profiles
        ADD COLUMN IF NOT EXISTS is_paused BOOLEAN DEFAULT FALSE;
        """,
        """
        ALTER TABLE backup_profiles
        ADD COLUMN IF NOT EXISTS auto_verify BOOLEAN DEFAULT TRUE;
        """,
        """
        ALTER TABLE backup_profiles
        ADD COLUMN IF NOT EXISTS verify_schedule_cron VARCHAR;
        """,
        """
        ALTER TABLE backup_profiles
        ADD COLUMN IF NOT EXISTS verify_target_host VARCHAR;
        """,
        """
        ALTER TABLE backup_profiles
        ADD COLUMN IF NOT EXISTS verify_target_port INTEGER;
        """,
        """
        ALTER TABLE backup_profiles
        ADD COLUMN IF NOT EXISTS verify_target_database VARCHAR;
        """,
        """
        ALTER TABLE backup_profiles
        ADD COLUMN IF NOT EXISTS verify_target_username VARCHAR;
        """,
        """
        ALTER TABLE backup_profiles
        ADD COLUMN IF NOT EXISTS verify_target_password_encrypted VARCHAR;
        """,
        """
        ALTER TABLE backup_profiles
        ADD COLUMN IF NOT EXISTS heartbeat_url_encrypted VARCHAR;
        """,
        """
        ALTER TABLE backup_profiles
        ADD COLUMN IF NOT EXISTS primary_destination_id INTEGER REFERENCES storage_destinations(id) ON DELETE SET NULL;
        """,
        """
        ALTER TABLE backup_profiles
        ADD COLUMN IF NOT EXISTS secondary_destination_id INTEGER REFERENCES storage_destinations(id) ON DELETE SET NULL;
        """,
        """
        ALTER TABLE backups
        ADD COLUMN IF NOT EXISTS storage_destination_id INTEGER REFERENCES storage_destinations(id) ON DELETE SET NULL;
        """,
        """
        ALTER TABLE backups
        ADD COLUMN IF NOT EXISTS replica_destination_id INTEGER REFERENCES storage_destinations(id) ON DELETE SET NULL;
        """,
        """
        ALTER TABLE backups
        ADD COLUMN IF NOT EXISTS replica_file_path VARCHAR;
        """,
        """
        ALTER TABLE backups
        ADD COLUMN IF NOT EXISTS replica_status VARCHAR(24);
        """,
        """
        ALTER TABLE backups
        ADD COLUMN IF NOT EXISTS replica_error TEXT;
        """,
        """
        ALTER TABLE backups
        ADD COLUMN IF NOT EXISTS object_lock_until TIMESTAMPTZ;
        """,
        """
        ALTER TABLE backups
        ADD COLUMN IF NOT EXISTS object_lock_mode VARCHAR(16);
        """,
        """
        ALTER TABLE backups
        ADD COLUMN IF NOT EXISTS notes TEXT;
        """,
        """
        ALTER TABLE backups
        ADD COLUMN IF NOT EXISTS checksum VARCHAR(64);
        """,
        """
        ALTER TABLE backups
        ADD COLUMN IF NOT EXISTS verified_at TIMESTAMPTZ;
        """,
        """
        ALTER TABLE backups
        ADD COLUMN IF NOT EXISTS dry_run_status VARCHAR(32);
        """,
        """
        ALTER TABLE backups
        ADD COLUMN IF NOT EXISTS dry_run_at TIMESTAMPTZ;
        """,
        """
        ALTER TABLE backups
        ADD COLUMN IF NOT EXISTS dry_run_details TEXT;
        """,
        """
        ALTER TABLE restores
        ALTER COLUMN target_password DROP NOT NULL;
        """,
    ]

    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        try:
            # SQLAlchemy stores Python Enum member names (UPPERCASE) in PostgreSQL.
            conn.execute(text("ALTER TYPE databasetype ADD VALUE IF NOT EXISTS 'MONGODB';"))
            conn.execute(text("ALTER TYPE databasetype ADD VALUE IF NOT EXISTS 'REDIS';"))
            conn.execute(text("ALTER TYPE databasetype ADD VALUE IF NOT EXISTS 'SQLITE';"))
        except Exception as e:
            logger.warning("Enum migration skipped or failed: %s", e)

    with engine.connect() as conn:
        for stmt in statements:
            try:
                conn.execute(text(stmt))
                conn.commit()
            except Exception as e:
                conn.rollback()
                logger.warning("Migration statement skipped or failed: %s", e)
