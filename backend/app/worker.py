"""
Dedicated SafeDump background worker process.

Run with:
    python -m app.worker

Responsibilities:
  - Polls PostgreSQL for PENDING backup & restore jobs using FOR UPDATE SKIP LOCKED
    so API containers can scale freely to multiple workers (`--workers N`).
  - Uses a PostgreSQL advisory lock so even with multiple worker replicas, only ONE
    leader runs cron schedules and daily retention cleanup.
  - Periodically syncs cron schedules from PostgreSQL so API schedule edits, pauses,
    resumes, and deletes apply automatically without IPC.
  - Writes a heartbeat timestamp file for Docker healthchecks.
"""
import logging
import signal
import threading
import time
from pathlib import Path

from sqlalchemy import text

from app.config import settings
from app.database import Base, engine
from app.migrations import run_migrations
from app.services.job_runner import process_one_pending_job

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("safedump.worker")

HEARTBEAT_FILE = Path("/tmp/safedump_worker_heartbeat")


def _write_heartbeat() -> None:
    try:
        HEARTBEAT_FILE.write_text(str(time.time()), encoding="utf-8")
    except OSError as exc:
        logger.warning("Failed to write worker heartbeat: %s", exc)


def _try_acquire_leader_lock(lock_id: int):
    """
    Attempt to acquire a session-level PostgreSQL advisory lock.
    Returns the open connection holding the lock if acquired, else None.
    """
    if engine.dialect.name != "postgresql":
        return None
    conn = engine.connect()
    try:
        acquired = conn.execute(
            text("SELECT pg_try_advisory_lock(:id)"),
            {"id": lock_id},
        ).scalar()
        if acquired:
            return conn
        conn.close()
        return None
    except Exception as exc:
        logger.warning("Could not acquire advisory lock: %s", exc)
        conn.close()
        return None


def main() -> None:
    settings.validate_production_settings()
    Base.metadata.create_all(bind=engine)
    run_migrations()

    stop_event = threading.Event()

    def _handle_signal(signum, _frame):
        logger.info("Received signal %s; shutting down gracefully after current job...", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    leader_conn = _try_acquire_leader_lock(settings.WORKER_ADVISORY_LOCK_ID)
    scheduler_service = None
    last_sync = 0.0

    if leader_conn is not None or engine.dialect.name != "postgresql":
        from app.services.scheduler_service import scheduler_service as sched

        scheduler_service = sched
        scheduler_service.sync_scheduled_backups()
        scheduler_service.start_retention_cleanup_job()
        last_sync = time.monotonic()
        logger.info("SafeDump worker started as SCHEDULER LEADER + JOB RUNNER")
    else:
        logger.info("SafeDump worker started as JOB RUNNER (another worker holds scheduler lock)")

    try:
        while not stop_event.is_set():
            _write_heartbeat()

            if scheduler_service is not None:
                now = time.monotonic()
                if now - last_sync >= settings.WORKER_SCHEDULE_SYNC_SECONDS:
                    scheduler_service.sync_scheduled_backups()
                    last_sync = now

            try:
                did_work = process_one_pending_job()
            except Exception:
                logger.exception("Error while processing queued job")
                did_work = False

            if not did_work:
                stop_event.wait(timeout=settings.WORKER_POLL_INTERVAL_SECONDS)
    finally:
        if scheduler_service is not None:
            scheduler_service.shutdown()
        if leader_conn is not None:
            try:
                leader_conn.execute(
                    text("SELECT pg_advisory_unlock(:id)"),
                    {"id": settings.WORKER_ADVISORY_LOCK_ID},
                )
            except Exception:
                pass
            leader_conn.close()
        logger.info("SafeDump worker stopped cleanly")


if __name__ == "__main__":
    main()
