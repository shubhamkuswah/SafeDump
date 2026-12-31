import gzip
import hashlib
import logging
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from typing import Iterator, Optional, Tuple

from minio import Minio
from minio.error import S3Error
from minio.retention import Retention

from app.auth import decrypt_password
from app.config import settings
from app.models import Backup, BackupProfile, DatabaseType, StorageDestination
from app.services.alert_service import alert_service
from app.services.encryption_service import encrypt_file
from app.services.mongo_helper import detect_mongo_auth_source, mongo_password_config
from app.services.pg_client import detect_pg_server_major_version, select_pg_binary
from app.services.redis_helper import dump_redis_database
from app.services.sqlite_helper import backup_sqlite_database

logger = logging.getLogger(__name__)

_CHUNK_SIZE = 64 * 1024  # 64 KiB


def compute_file_sha256(path: str) -> str:
    """Compute SHA-256 hex digest of a local file without loading it into memory."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(_CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_backup_locked(backup: Backup, now: Optional[datetime] = None) -> bool:
    """Return True if the backup is currently protected by S3 Object Lock."""
    until = getattr(backup, "object_lock_until", None)
    if until is None:
        return False
    if until.tzinfo is None:
        until = until.replace(tzinfo=timezone.utc)
    ref = now or datetime.now(timezone.utc)
    return until > ref


class StorageService:
    def __init__(
        self,
        *,
        endpoint: Optional[str] = None,
        external_url: Optional[str] = None,
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        bucket: Optional[str] = None,
        use_ssl: Optional[bool] = None,
        region: Optional[str] = None,
        object_lock_enabled: bool = False,
        object_lock_mode: Optional[str] = None,
        object_lock_days: int = 0,
    ):
        self._endpoint = endpoint
        self._external_url = external_url
        self._access_key = access_key
        self._secret_key = secret_key
        self._bucket = bucket
        self._use_ssl = use_ssl
        self._region = region
        self.object_lock_enabled = object_lock_enabled
        self.object_lock_mode = (object_lock_mode or "GOVERNANCE").upper()
        self.object_lock_days = int(object_lock_days or 0)
        self._client: Optional[Minio] = None
        self._bucket_checked = False

    @classmethod
    def from_destination(cls, dest: StorageDestination) -> "StorageService":
        return cls(
            endpoint=dest.endpoint,
            external_url=dest.external_url or f"{'https' if dest.use_ssl else 'http'}://{dest.endpoint}",
            access_key=decrypt_password(dest.access_key_encrypted),
            secret_key=decrypt_password(dest.secret_key_encrypted),
            bucket=dest.bucket,
            use_ssl=bool(dest.use_ssl),
            region=dest.region or None,
            object_lock_enabled=bool(dest.object_lock_enabled),
            object_lock_mode=dest.object_lock_mode or "GOVERNANCE",
            object_lock_days=int(dest.object_lock_days or 0),
        )

    @property
    def endpoint(self) -> str:
        return self._endpoint or settings.storage_endpoint

    @property
    def external_url(self) -> str:
        return self._external_url or settings.storage_external_url

    @property
    def bucket(self) -> str:
        return self._bucket or settings.storage_bucket

    @property
    def use_ssl(self) -> bool:
        return settings.storage_use_ssl if self._use_ssl is None else self._use_ssl

    @property
    def client(self) -> Minio:
        if self._client is None:
            kwargs = {
                "access_key": self._access_key or settings.storage_access_key,
                "secret_key": self._secret_key or settings.storage_secret_key,
                "secure": self.use_ssl,
            }
            if self._region:
                kwargs["region"] = self._region
            self._client = Minio(self.endpoint, **kwargs)
        if not self._bucket_checked:
            self._ensure_bucket_exists()
        return self._client

    def _ensure_bucket_exists(self) -> None:
        """Create bucket if it doesn't exist."""
        try:
            if not self._client.bucket_exists(self.bucket):
                self._client.make_bucket(self.bucket, object_lock=self.object_lock_enabled)
            self._bucket_checked = True
        except Exception as e:
            logger.warning("Could not verify/create storage bucket '%s': %s", self.bucket, e)

    def upload_file(self, local_path: str, object_name: str) -> Tuple[str, int]:
        """Upload file to storage and return (object_name, file_size)."""
        obj, size, _, _ = self.upload_file_with_lock(local_path, object_name)
        return obj, size

    def upload_file_with_lock(
        self, local_path: str, object_name: str
    ) -> Tuple[str, int, Optional[datetime], Optional[str]]:
        """Upload file (optionally applying S3 Object Lock retention) and return metadata."""
        try:
            file_size = os.path.getsize(local_path)
            lock_until: Optional[datetime] = None
            lock_mode: Optional[str] = None
            retention = None
            if self.object_lock_enabled and self.object_lock_days > 0:
                lock_mode = self.object_lock_mode if self.object_lock_mode in ("GOVERNANCE", "COMPLIANCE") else "GOVERNANCE"
                lock_until = datetime.now(timezone.utc) + timedelta(days=self.object_lock_days)
                retention = Retention(lock_mode, lock_until)
            self.client.fput_object(
                self.bucket,
                object_name,
                local_path,
                retention=retention,
            )
            return object_name, file_size, lock_until, lock_mode
        except S3Error as e:
            raise RuntimeError(f"Failed to upload to storage ({self.endpoint}/{self.bucket}): {e}") from e

    def download_file(self, object_name: str, local_path: str) -> None:
        """Download file from storage."""
        try:
            self.client.fget_object(
                self.bucket,
                object_name,
                local_path,
            )
        except S3Error as e:
            raise RuntimeError(f"Failed to download from storage: {e}") from e

    def delete_file(self, object_name: str) -> None:
        """Delete file from storage."""
        try:
            self.client.remove_object(self.bucket, object_name)
        except S3Error as e:
            logger.error("Error deleting object '%s' from storage: %s", object_name, e)

    def stream_object(self, object_name: str, chunk_size: int = _CHUNK_SIZE) -> Iterator[bytes]:
        """Stream an object from storage in chunks and always release the connection."""
        response = self.client.get_object(self.bucket, object_name)
        try:
            for chunk in response.stream(chunk_size):
                yield chunk
        finally:
            response.close()
            response.release_conn()

    def compute_object_sha256(self, object_name: str) -> Tuple[str, int]:
        """Stream an object from storage and return (sha256_hex, byte_count)."""
        digest = hashlib.sha256()
        total_bytes = 0
        for chunk in self.stream_object(object_name):
            digest.update(chunk)
            total_bytes += len(chunk)
        return digest.hexdigest(), total_bytes

    def get_presigned_url(self, object_name: str, expires: int = 3600) -> str:
        """Generate a presigned URL for downloading a file (expires in 1 hour by default)."""
        try:
            url = self.client.presigned_get_object(
                self.bucket,
                object_name,
                expires=timedelta(seconds=expires),
            )
            pattern = r"(https?://)[^/]+(/.+)"
            return re.sub(pattern, f"{self.external_url}\\2", url)
        except S3Error as e:
            raise RuntimeError(f"Failed to generate download URL: {e}") from e


def get_storage_for_destination(db, destination_id: Optional[int]) -> StorageService:
    """Resolve a StorageService from a DB destination ID, or fall back to global .env storage."""
    if db is not None and destination_id is not None:
        dest = db.query(StorageDestination).filter(StorageDestination.id == destination_id).first()
        if dest is not None:
            return StorageService.from_destination(dest)
    return storage_service


class BackupService:
    def __init__(self):
        self.storage = StorageService()

    def create_backup(
        self,
        profile: BackupProfile,
        backup_id: int,
        db=None,
    ) -> Tuple[str, int, str]:
        """
        Create a database backup and upload to storage.
        Returns (s3_path, file_size, sha256_checksum) on success.
        """
        result = self.create_backup_with_metadata(profile, backup_id, db=db)
        return result["file_path"], result["file_size"], result["checksum"]

    def create_backup_with_metadata(
        self,
        profile: BackupProfile,
        backup_id: int,
        db=None,
    ) -> dict:
        """
        Create a backup, upload to primary destination (with optional S3 Object Lock),
        and mirror to secondary off-site destination if configured (3-2-1 backups).
        """
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        temp_dir = "/tmp/safedump_backups"
        os.makedirs(temp_dir, exist_ok=True)

        if profile.database_type == DatabaseType.POSTGRESQL:
            ext = "dump"
        elif profile.database_type == DatabaseType.MONGODB:
            ext = "archive"
        elif profile.database_type == DatabaseType.REDIS:
            ext = "redis.json"
        elif profile.database_type == DatabaseType.SQLITE:
            ext = "sqlite"
        else:
            ext = "sql"
        raw_file = f"{temp_dir}/backup_{backup_id}_{timestamp}.{ext}"
        final_file = raw_file
        temp_files = [raw_file]

        try:
            if profile.database_type == DatabaseType.POSTGRESQL:
                self._backup_postgresql(profile, raw_file)
            elif profile.database_type in (DatabaseType.MYSQL, DatabaseType.MARIADB):
                self._backup_mysql(profile, raw_file)
            elif profile.database_type == DatabaseType.MONGODB:
                self._backup_mongodb(profile, raw_file)
            elif profile.database_type == DatabaseType.REDIS:
                self._backup_redis(profile, raw_file)
            elif profile.database_type == DatabaseType.SQLITE:
                backup_sqlite_database(profile.database_name, raw_file)
            else:
                raise ValueError(f"Unsupported database type: {profile.database_type}")

            if profile.compression:
                compressed_file = f"{raw_file}.gz"
                temp_files.append(compressed_file)
                with open(raw_file, "rb") as f_in, gzip.open(compressed_file, "wb") as f_out:
                    shutil.copyfileobj(f_in, f_out, length=_CHUNK_SIZE)
                os.remove(raw_file)
                final_file = compressed_file

            if profile.encryption:
                encrypted_file = f"{final_file}.enc"
                temp_files.append(encrypted_file)
                encrypt_file(final_file, encrypted_file)
                os.remove(final_file)
                final_file = encrypted_file

            checksum = compute_file_sha256(final_file)
            suffix = (".gz" if profile.compression else "") + (".enc" if profile.encryption else "")
            s3_key = f"backups/{profile.id}/{backup_id}_{timestamp}.{ext}{suffix}"

            primary_storage = get_storage_for_destination(db, getattr(profile, "primary_destination_id", None))
            if primary_storage is storage_service and self.storage is not storage_service:
                primary_storage = self.storage
            s3_path, file_size, lock_until, lock_mode = primary_storage.upload_file_with_lock(final_file, s3_key)

            meta = {
                "file_path": s3_path,
                "file_size": file_size,
                "checksum": checksum,
                "storage_destination_id": getattr(profile, "primary_destination_id", None),
                "object_lock_until": lock_until,
                "object_lock_mode": lock_mode,
                "replica_destination_id": None,
                "replica_file_path": None,
                "replica_status": None,
                "replica_error": None,
            }

            secondary_id = getattr(profile, "secondary_destination_id", None)
            if db is not None and secondary_id is not None and secondary_id != getattr(profile, "primary_destination_id", None):
                meta["replica_destination_id"] = secondary_id
                try:
                    sec_storage = get_storage_for_destination(db, secondary_id)
                    rep_path, _, rep_lock_until, rep_lock_mode = sec_storage.upload_file_with_lock(final_file, s3_key)
                    meta["replica_file_path"] = rep_path
                    meta["replica_status"] = "completed"
                    if rep_lock_until and (lock_until is None or rep_lock_until > lock_until):
                        meta["object_lock_until"] = rep_lock_until
                        meta["object_lock_mode"] = rep_lock_mode
                    logger.info("Replicated backup #%d to secondary destination #%d", backup_id, secondary_id)
                except Exception as rep_exc:
                    logger.exception("Secondary replication failed for backup #%d", backup_id)
                    meta["replica_status"] = "failed"
                    meta["replica_error"] = str(rep_exc)[:500]

            return meta
        finally:
            for path in temp_files:
                if os.path.exists(path):
                    try:
                        os.remove(path)
                    except OSError as exc:
                        logger.warning("Failed to remove temp backup file '%s': %s", path, exc)

    def verify_backup(self, backup: Backup, db=None) -> Tuple[bool, Optional[str], Optional[str], str]:
        """
        Verify a backup stored in object storage via streaming SHA-256.
        Returns (verified, expected_checksum, actual_checksum, message).
        """
        if not backup.file_path:
            return False, backup.checksum, None, "Backup has no stored file path."

        target_storage = get_storage_for_destination(db, getattr(backup, "storage_destination_id", None))
        if target_storage is storage_service and self.storage is not storage_service:
            target_storage = self.storage
        actual_checksum, byte_count = target_storage.compute_object_sha256(backup.file_path)
        if byte_count == 0:
            return False, backup.checksum, actual_checksum, "Stored backup file is empty (0 bytes)."

        if backup.checksum is None:
            return (
                True,
                None,
                actual_checksum,
                "Backup file exists and is non-empty. Baseline SHA-256 checksum recorded.",
            )

        if actual_checksum == backup.checksum:
            return True, backup.checksum, actual_checksum, "SHA-256 checksum verified successfully."

        return (
            False,
            backup.checksum,
            actual_checksum,
            "Checksum mismatch detected! The backup file may be corrupted or modified.",
        )

    def _backup_postgresql(self, profile: BackupProfile, output_file: str) -> None:
        """Backup PostgreSQL database using a version-matched pg_dump binary."""
        password = decrypt_password(profile.encrypted_password)

        server_major, server_ver = detect_pg_server_major_version(
            profile.host,
            profile.port,
            profile.database_name,
            profile.username,
            password,
        )
        pg_dump_bin = select_pg_binary("pg_dump", server_major)
        logger.info(
            "Running PostgreSQL backup for profile %d (server=%s, client=%s)",
            profile.id,
            server_ver or server_major or "unknown",
            pg_dump_bin,
        )

        env = os.environ.copy()
        env["PGPASSWORD"] = password

        cmd = [
            pg_dump_bin,
            "-h", profile.host,
            "-p", str(profile.port),
            "-U", profile.username,
            "-d", profile.database_name,
            "-F", "c",  # Custom format
            "-f", output_file,
        ]

        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"pg_dump failed ({pg_dump_bin}): {result.stderr.strip()}")

    def _backup_mysql(self, profile: BackupProfile, output_file: str) -> None:
        """Backup MySQL/MariaDB database using mysqldump."""
        password = decrypt_password(profile.encrypted_password)

        env = os.environ.copy()
        env["MYSQL_PWD"] = password

        cmd = [
            "mysqldump",
            "-h", profile.host,
            "-P", str(profile.port),
            "-u", profile.username,
        ]
        if not settings.MYSQL_SSL:
            cmd.append("--skip-ssl")
        cmd.extend([profile.database_name, "--result-file", output_file])

        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"mysqldump failed: {result.stderr.strip()}")

    def _backup_mongodb(self, profile: BackupProfile, output_file: str) -> None:
        """Backup MongoDB database using mongodump --archive with mode-0600 password config."""
        password = decrypt_password(profile.encrypted_password)
        auth_source = "admin"
        if profile.username:
            auth_source, _ = detect_mongo_auth_source(
                profile.host,
                profile.port,
                profile.database_name,
                profile.username,
                password,
            )

        cmd = [
            "mongodump",
            "--host", profile.host,
            "--port", str(profile.port),
            "--db", profile.database_name,
            f"--archive={output_file}",
        ]
        if profile.username:
            cmd.extend(["--username", profile.username, "--authenticationDatabase", auth_source])
            with mongo_password_config(password) as cfg_path:
                cmd.extend(["--config", cfg_path])
                result = subprocess.run(cmd, capture_output=True, text=True)
        else:
            result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            raise RuntimeError(f"mongodump failed: {result.stderr.strip()}")

    def _backup_redis(self, profile: BackupProfile, output_file: str) -> None:
        """Backup Redis database as a portable DUMP/PTTL JSON snapshot over RESP2."""
        password = decrypt_password(profile.encrypted_password) if profile.encrypted_password else ""
        key_count = dump_redis_database(
            host=profile.host,
            port=profile.port or 6379,
            database_name=profile.database_name,
            output_file=output_file,
            username=profile.username or "",
            password=password or "",
        )
        logger.info("Redis backup completed for profile %d (%d key(s))", profile.id, key_count)

    def create_backup_sync(self, db, backup: Backup, profile: BackupProfile) -> None:
        """Synchronous backup creation for the scheduler (updates backup record directly)."""
        from app.models import BackupStatus

        try:
            backup.status = BackupStatus.IN_PROGRESS
            backup.started_at = datetime.now(timezone.utc)
            db.commit()

            file_path, file_size, checksum = self.create_backup(profile, backup.id)

            backup.status = BackupStatus.COMPLETED
            backup.file_path = file_path
            backup.file_size = file_size
            backup.checksum = checksum
            backup.completed_at = datetime.now(timezone.utc)
            db.commit()

            if getattr(profile, "auto_verify", True):
                from app.services.restore_service import restore_service

                restore_service.run_auto_verify(db, backup, profile)
        except Exception as e:
            backup.status = BackupStatus.FAILED
            backup.error_message = str(e)
            backup.completed_at = datetime.now(timezone.utc)
            db.commit()
            alert_service.send_user_alert(
                db=db,
                user_id=profile.user_id,
                event_kind="backup_failure",
                title="Scheduled Backup Failed",
                message=f"Scheduled backup #{backup.id} failed for profile '{profile.name}'.",
                details={
                    "Profile": profile.name,
                    "Database": f"{profile.database_type.value}://{profile.host}:{profile.port}/{profile.database_name}",
                    "Backup ID": str(backup.id),
                    "Error": str(e)[:500],
                },
            )
            raise


storage_service = StorageService()
backup_service = BackupService()
