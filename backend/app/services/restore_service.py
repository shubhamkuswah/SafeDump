import gzip
import json
import logging
import os
import re
import shutil
import subprocess
import uuid
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

from app.config import settings
from app.models import Backup, BackupProfile, DatabaseType
from app.services.alert_service import alert_service
from app.services.backup_service import (
    compute_file_sha256,
    get_storage_for_destination,
    storage_service,
)
from app.services.encryption_service import decrypt_file
from app.services.mongo_helper import (
    count_mongo_collections,
    detect_mongo_auth_source,
    mongo_password_config,
    parse_mongo_archive_summary,
)
from app.services.pg_client import detect_pg_server_major_version, select_pg_binary
from app.services.redis_helper import (
    count_redis_keys,
    parse_redis_snapshot_summary,
    restore_redis_database,
)
from app.services.sqlite_helper import inspect_sqlite_backup, restore_sqlite_database

logger = logging.getLogger(__name__)

_CHUNK_SIZE = 64 * 1024  # 64 KiB

_IGNORABLE_PG_RESTORE_ERRORS = (
    "transaction_timeout",
    "transaction_read_only",
    "default_transaction_read_only",
    "idle_in_transaction_session_timeout",
)


def has_fatal_pg_restore_error(stderr: str) -> bool:
    """
    Determine whether pg_restore stderr contains any real (non-ignorable) error.
    Only ignores known benign version-compatibility parameter errors.
    """
    error_lines = [
        line.strip().lower()
        for line in stderr.splitlines()
        if "error:" in line.lower()
    ]
    if not error_lines:
        return False

    for line in error_lines:
        if not any(ignorable in line for ignorable in _IGNORABLE_PG_RESTORE_ERRORS):
            return True
    return False


def parse_pg_toc_summary(toc_output: str) -> Dict[str, int]:
    """Count object types from `pg_restore --list` output."""
    counts = {
        "tables": 0,
        "table_data": 0,
        "views": 0,
        "sequences": 0,
        "indexes": 0,
        "functions": 0,
        "total_entries": 0,
    }
    for line in toc_output.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(";"):
            continue
        counts["total_entries"] += 1
        if " TABLE DATA " in line:
            counts["table_data"] += 1
        elif " TABLE " in line:
            counts["tables"] += 1
        elif " VIEW " in line:
            counts["views"] += 1
        elif " SEQUENCE " in line:
            counts["sequences"] += 1
        elif " INDEX " in line:
            counts["indexes"] += 1
        elif " FUNCTION " in line:
            counts["functions"] += 1
    return counts


def parse_mysql_dump_summary(sql_path: str) -> Dict[str, object]:
    """Stream-inspect a MySQL/MariaDB SQL dump file for structural sanity."""
    counts = {
        "tables": 0,
        "inserts": 0,
        "views": 0,
        "has_completion_marker": False,
    }
    create_table_re = re.compile(r"^\s*CREATE\s+TABLE\b", re.IGNORECASE)
    insert_re = re.compile(r"^\s*INSERT\s+INTO\b", re.IGNORECASE)
    create_view_re = re.compile(r"^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:ALGORITHM=.*\s+)?VIEW\b", re.IGNORECASE)

    with open(sql_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if create_table_re.match(line):
                counts["tables"] += 1
            elif insert_re.match(line):
                counts["inserts"] += 1
            elif create_view_re.match(line):
                counts["views"] += 1
            elif "dump completed" in line.lower():
                counts["has_completion_marker"] = True
    return counts


class RestoreService:
    def __init__(self):
        self.storage = storage_service

    def _prepare_plain_dump(self, backup: Backup, tag: str, db=None) -> Tuple[str, list[str], bool]:
        """
        Download backup, optionally decrypt (.enc) and decompress (.gz).
        Returns (plain_dump_path, all_temp_files_to_clean, checksum_verified).
        """
        if not backup.file_path:
            raise ValueError("Backup has no stored file path.")

        temp_dir = "/tmp/safedump_restores"
        os.makedirs(temp_dir, exist_ok=True)

        downloaded_file = f"{temp_dir}/restore_{tag}_backup_{backup.id}"
        active_file = downloaded_file
        temp_files = [downloaded_file]

        target_storage = get_storage_for_destination(db, getattr(backup, "storage_destination_id", None))
        target_storage.download_file(backup.file_path, downloaded_file)

        # Verify checksum against the exact stored artifact before decrypting/decompressing.
        checksum_verified = False
        if backup.checksum:
            actual_checksum = compute_file_sha256(downloaded_file)
            if actual_checksum != backup.checksum:
                raise RuntimeError(
                    "Backup checksum mismatch before restore! "
                    f"Expected {backup.checksum[:12]}..., got {actual_checksum[:12]}..."
                )
            checksum_verified = True

        logical_name = backup.file_path
        if logical_name.endswith(".enc"):
            decrypted_file = f"{active_file}.decrypted"
            temp_files.append(decrypted_file)
            decrypt_file(active_file, decrypted_file)
            os.remove(active_file)
            active_file = decrypted_file
            logical_name = logical_name[:-4]

        if logical_name.endswith(".gz"):
            decompressed_file = f"{active_file}.decompressed"
            temp_files.append(decompressed_file)
            with gzip.open(active_file, "rb") as f_in, open(decompressed_file, "wb") as f_out:
                shutil.copyfileobj(f_in, f_out, length=_CHUNK_SIZE)
            os.remove(active_file)
            active_file = decompressed_file

        return active_file, temp_files, checksum_verified

    def _cleanup_files(self, temp_files: list[str]) -> None:
        for path in temp_files:
            if os.path.exists(path):
                try:
                    os.remove(path)
                except OSError as exc:
                    logger.warning("Failed to remove temp restore file '%s': %s", path, exc)

    def restore_backup(
        self,
        backup: Backup,
        profile: BackupProfile,
        target_host: str,
        target_port: int,
        target_database: str,
        target_username: str,
        target_password: str,
        restore_id: Optional[int] = None,
        db=None,
    ) -> None:
        """Restore a backup to a target database."""
        unique_tag = str(restore_id) if restore_id is not None else uuid.uuid4().hex
        temp_files: list[str] = []

        try:
            active_file, temp_files, _ = self._prepare_plain_dump(backup, unique_tag, db=db)

            if profile.database_type == DatabaseType.POSTGRESQL:
                self._restore_postgresql(
                    active_file,
                    target_host,
                    target_port,
                    target_database,
                    target_username,
                    target_password,
                )
            elif profile.database_type in (DatabaseType.MYSQL, DatabaseType.MARIADB):
                self._restore_mysql(
                    active_file,
                    target_host,
                    target_port,
                    target_database,
                    target_username,
                    target_password,
                )
            elif profile.database_type == DatabaseType.MONGODB:
                self._restore_mongodb(
                    active_file,
                    profile.database_name,
                    target_host,
                    target_port,
                    target_database,
                    target_username,
                    target_password,
                )
            elif profile.database_type == DatabaseType.REDIS:
                restore_redis_database(
                    active_file,
                    target_host,
                    target_port or 6379,
                    target_database,
                    username=target_username or "",
                    password=target_password or "",
                )
            elif profile.database_type == DatabaseType.SQLITE:
                restore_sqlite_database(active_file, target_database)
            else:
                raise ValueError(f"Unsupported database type: {profile.database_type}")
        finally:
            self._cleanup_files(temp_files)

    def dry_run_restore(
        self,
        backup: Backup,
        profile: BackupProfile,
        target: Optional[dict] = None,
        db=None,
    ) -> dict:
        """
        Validate that a backup can actually be decrypted, decompressed, and restored.
        - Without `target`: performs full archive structural validation (`pg_restore --list`
          for PostgreSQL, streaming SQL structure check for MySQL/MariaDB).
        - With `target`: also executes a real restore against a scratch database and counts tables.
        """
        unique_tag = f"dryrun_{uuid.uuid4().hex}"
        temp_files: list[str] = []
        encrypted = bool(backup.file_path and backup.file_path.endswith(".enc"))
        mode = "live_restore" if target else "archive"

        # Safety guardrail: never dry-run restore directly onto the source database.
        if target:
            if profile.database_type == DatabaseType.SQLITE:
                same_db = os.path.abspath(target["target_database"].strip()) == os.path.abspath(
                    profile.database_name.strip()
                )
                if same_db:
                    raise ValueError(
                        "Safety check: dry-run target cannot be the same SQLite file as the source backup profile."
                    )
            else:
                same_host = target["target_host"].strip().lower() == profile.host.strip().lower()
                same_port = int(target["target_port"]) == int(profile.port)
                same_db = target["target_database"].strip() == profile.database_name.strip()
                if same_host and same_port and same_db:
                    raise ValueError(
                        "Safety check: dry-run target cannot be the same database as the source backup profile."
                    )

        try:
            active_file, temp_files, checksum_verified = self._prepare_plain_dump(backup, unique_tag, db=db)

            if profile.database_type == DatabaseType.POSTGRESQL:
                pg_restore_bin = select_pg_binary("pg_restore")
                toc = subprocess.run(
                    [pg_restore_bin, "--list", active_file],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                if toc.returncode != 0:
                    return {
                        "passed": False,
                        "mode": mode,
                        "checksum_verified": checksum_verified,
                        "encrypted": encrypted,
                        "table_count": None,
                        "summary": {"error": toc.stderr.strip()},
                        "message": f"Archive validation failed: {toc.stderr.strip()}",
                    }
                summary = parse_pg_toc_summary(toc.stdout)
                table_count = summary["tables"]
            elif profile.database_type in (DatabaseType.MYSQL, DatabaseType.MARIADB):
                summary = parse_mysql_dump_summary(active_file)
                table_count = int(summary["tables"])
                if table_count == 0 and not summary["has_completion_marker"]:
                    return {
                        "passed": False,
                        "mode": mode,
                        "checksum_verified": checksum_verified,
                        "encrypted": encrypted,
                        "table_count": 0,
                        "summary": summary,
                        "message": "SQL dump appears empty or incomplete (no tables or completion marker found).",
                    }
            elif profile.database_type == DatabaseType.MONGODB:
                summary = parse_mongo_archive_summary(active_file)
                if not summary.get("valid"):
                    return {
                        "passed": False,
                        "mode": mode,
                        "checksum_verified": checksum_verified,
                        "encrypted": encrypted,
                        "table_count": None,
                        "summary": summary,
                        "message": f"Archive validation failed: {summary.get('error', 'invalid archive')}",
                    }
                table_count = int(summary["collections"])
            elif profile.database_type == DatabaseType.REDIS:
                summary = parse_redis_snapshot_summary(active_file)
                if not summary.get("valid"):
                    return {
                        "passed": False,
                        "mode": mode,
                        "checksum_verified": checksum_verified,
                        "encrypted": encrypted,
                        "table_count": None,
                        "summary": summary,
                        "message": f"Redis snapshot validation failed: {summary.get('error', 'invalid snapshot')}",
                    }
                table_count = int(summary["keys"])
            elif profile.database_type == DatabaseType.SQLITE:
                summary = inspect_sqlite_backup(active_file)
                if not summary.get("valid"):
                    return {
                        "passed": False,
                        "mode": mode,
                        "checksum_verified": checksum_verified,
                        "encrypted": encrypted,
                        "table_count": None,
                        "summary": summary,
                        "message": f"SQLite integrity check failed: {summary.get('error', 'corrupted database')}",
                    }
                table_count = int(summary["tables"])
            else:
                raise ValueError(f"Unsupported database type: {profile.database_type}")

            if target:
                if profile.database_type == DatabaseType.POSTGRESQL:
                    self._restore_postgresql(
                        active_file,
                        target["target_host"],
                        target["target_port"],
                        target["target_database"],
                        target["target_username"],
                        target["target_password"],
                    )
                    live_tables = self._count_postgres_tables(target)
                elif profile.database_type == DatabaseType.MONGODB:
                    self._restore_mongodb(
                        active_file,
                        profile.database_name,
                        target["target_host"],
                        target["target_port"],
                        target["target_database"],
                        target["target_username"],
                        target["target_password"],
                    )
                    live_tables = count_mongo_collections(
                        target["target_host"],
                        target["target_port"],
                        target["target_database"],
                        target["target_username"],
                        target["target_password"],
                    )
                elif profile.database_type == DatabaseType.REDIS:
                    restore_redis_database(
                        active_file,
                        target["target_host"],
                        target["target_port"] or 6379,
                        target["target_database"],
                        username=target["target_username"] or "",
                        password=target["target_password"] or "",
                    )
                    live_tables = count_redis_keys(
                        target["target_host"],
                        target["target_port"] or 6379,
                        target["target_database"],
                        username=target["target_username"] or "",
                        password=target["target_password"] or "",
                    )
                elif profile.database_type == DatabaseType.SQLITE:
                    restore_sqlite_database(active_file, target["target_database"])
                    live_summary = inspect_sqlite_backup(target["target_database"])
                    live_tables = int(live_summary.get("tables", 0))
                else:
                    self._restore_mysql(
                        active_file,
                        target["target_host"],
                        target["target_port"],
                        target["target_database"],
                        target["target_username"],
                        target["target_password"],
                    )
                    live_tables = self._count_mysql_tables(target)

                summary["restored_tables"] = live_tables
                return {
                    "passed": True,
                    "mode": "live_restore",
                    "checksum_verified": checksum_verified,
                    "encrypted": encrypted,
                    "table_count": live_tables,
                    "summary": summary,
                    "message": (
                        f"Live test restore succeeded ({live_tables} table(s) verified in "
                        f"'{target['target_database']}')."
                    ),
                }

            return {
                "passed": True,
                "mode": "archive",
                "checksum_verified": checksum_verified,
                "encrypted": encrypted,
                "table_count": table_count,
                "summary": summary,
                "message": (
                    f"Dry-run archive validation passed ({table_count} table(s)"
                    + (", decrypted & verified" if encrypted else "")
                    + ")."
                ),
            }
        finally:
            self._cleanup_files(temp_files)

    def run_auto_verify(self, db, backup: Backup, profile: BackupProfile) -> None:
        """
        Automatically run archive dry-run verification after a backup completes.
        Records pass/fail on the backup and alerts on failure without removing the backup.
        """
        now = datetime.now(timezone.utc)
        try:
            result = self.dry_run_restore(backup, profile, db=db)
            backup.dry_run_status = "passed" if result["passed"] else "failed"
            backup.dry_run_at = now
            backup.dry_run_details = json.dumps(result["summary"])
            if result["passed"] and result["checksum_verified"]:
                backup.verified_at = now
            db.commit()

            if not result["passed"]:
                alert_service.send_user_alert(
                    db=db,
                    user_id=profile.user_id,
                    event_kind="verify_failure",
                    title="Auto Dry-Run Verification Failed",
                    message=f"Automatic post-backup check failed for backup #{backup.id} ('{profile.name}').",
                    details={
                        "Profile": profile.name,
                        "Backup ID": str(backup.id),
                        "Reason": result["message"][:500],
                    },
                )
        except Exception as exc:
            logger.exception("Auto dry-run verification failed for backup %d", backup.id)
            backup.dry_run_status = "failed"
            backup.dry_run_at = now
            backup.dry_run_details = json.dumps({"error": str(exc)[:500]})
            db.commit()
            alert_service.send_user_alert(
                db=db,
                user_id=profile.user_id,
                event_kind="verify_failure",
                title="Auto Dry-Run Verification Failed",
                message=f"Automatic post-backup check errored for backup #{backup.id} ('{profile.name}').",
                details={
                    "Profile": profile.name,
                    "Backup ID": str(backup.id),
                    "Error": str(exc)[:500],
                },
            )

    def _count_postgres_tables(self, target: dict) -> int:
        server_major, _ = detect_pg_server_major_version(
            target["target_host"],
            target["target_port"],
            target["target_database"],
            target["target_username"],
            target["target_password"],
        )
        psql_bin = select_pg_binary("psql", server_major)
        env = os.environ.copy()
        env["PGPASSWORD"] = target["target_password"]
        result = subprocess.run(
            [
                psql_bin,
                "-h", target["target_host"],
                "-p", str(target["target_port"]),
                "-U", target["target_username"],
                "-d", target["target_database"],
                "-t", "-A", "-c",
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema NOT IN ('pg_catalog', 'information_schema') AND table_type = 'BASE TABLE';",
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Failed to verify restored table count: {result.stderr.strip()}")
        return int(result.stdout.strip() or 0)

    def _count_mysql_tables(self, target: dict) -> int:
        env = os.environ.copy()
        env["MYSQL_PWD"] = target["target_password"]
        cmd = [
            "mysql",
            "-h", target["target_host"],
            "-P", str(target["target_port"]),
            "-u", target["target_username"],
        ]
        if not settings.MYSQL_SSL:
            cmd.append("--skip-ssl")
        cmd.extend([
            "-N", "-B", "-e",
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE';",
            target["target_database"],
        ])
        result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=15)
        if result.returncode != 0:
            raise RuntimeError(f"Failed to verify restored table count: {result.stderr.strip()}")
        return int(result.stdout.strip() or 0)

    def _restore_postgresql(
        self,
        dump_file: str,
        host: str,
        port: int,
        database: str,
        username: str,
        password: str,
    ) -> None:
        """Restore PostgreSQL database using a version-matched pg_restore binary."""
        server_major, server_ver = detect_pg_server_major_version(
            host, port, database, username, password
        )
        pg_restore_bin = select_pg_binary("pg_restore", server_major)
        logger.info(
            "Running PostgreSQL restore to %s:%s/%s (server=%s, client=%s)",
            host,
            port,
            database,
            server_ver or server_major or "unknown",
            pg_restore_bin,
        )

        env = os.environ.copy()
        env["PGPASSWORD"] = password

        cmd = [
            pg_restore_bin,
            "-h", host,
            "-p", str(port),
            "-U", username,
            "-d", database,
            "-c",
            "--if-exists",
            dump_file,
        ]

        result = subprocess.run(cmd, env=env, capture_output=True, text=True)

        if result.returncode != 0 and has_fatal_pg_restore_error(result.stderr):
            raise RuntimeError(f"pg_restore failed ({pg_restore_bin}): {result.stderr.strip()}")
        elif result.returncode != 0:
            logger.warning("pg_restore finished with ignorable compatibility warnings: %s", result.stderr.strip())

    def _restore_mysql(
        self,
        dump_file: str,
        host: str,
        port: int,
        database: str,
        username: str,
        password: str,
    ) -> None:
        """Restore MySQL/MariaDB database using mysql."""
        env = os.environ.copy()
        env["MYSQL_PWD"] = password

        cmd = [
            "mysql",
            "-h", host,
            "-P", str(port),
            "-u", username,
        ]
        if not settings.MYSQL_SSL:
            cmd.append("--skip-ssl")
        cmd.append(database)

        with open(dump_file, "r", encoding="utf-8", errors="replace") as f:
            result = subprocess.run(cmd, env=env, stdin=f, capture_output=True, text=True)

        if result.returncode != 0:
            raise RuntimeError(f"mysql restore failed: {result.stderr.strip()}")

    def _restore_mongodb(
        self,
        archive_file: str,
        source_database: str,
        host: str,
        port: int,
        target_database: str,
        username: str,
        password: str,
    ) -> None:
        """Restore MongoDB archive via mongorestore with namespace remapping & mode-0600 config."""
        auth_source = "admin"
        if username:
            auth_source, _ = detect_mongo_auth_source(host, port, target_database, username, password)

        cmd = [
            "mongorestore",
            "--host", host,
            "--port", str(port),
            "--drop",
            f"--archive={archive_file}",
            f"--nsFrom={source_database}.*",
            f"--nsTo={target_database}.*",
        ]
        if username:
            cmd.extend(["--username", username, "--authenticationDatabase", auth_source])
            with mongo_password_config(password) as cfg_path:
                cmd.extend(["--config", cfg_path])
                result = subprocess.run(cmd, capture_output=True, text=True)
        else:
            result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            raise RuntimeError(f"mongorestore failed: {result.stderr.strip()}")


restore_service = RestoreService()
