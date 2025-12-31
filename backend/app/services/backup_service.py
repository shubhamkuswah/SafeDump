import subprocess
import gzip
import os
from datetime import datetime
from minio import Minio
from minio.error import S3Error
from app.config import settings
from app.models import BackupProfile, DatabaseType
from app.auth import decrypt_password

class StorageService:
    def __init__(self):
        self.client = Minio(
            settings.MINIO_ENDPOINT,
            access_key=settings.MINIO_ACCESS_KEY,
            secret_key=settings.MINIO_SECRET_KEY,
            secure=settings.MINIO_USE_SSL
        )
        self._ensure_bucket_exists()
    
    def _ensure_bucket_exists(self):
        """Create bucket if it doesn't exist"""
        try:
            if not self.client.bucket_exists(settings.MINIO_BUCKET):
                self.client.make_bucket(settings.MINIO_BUCKET)
        except S3Error as e:
            print(f"Error ensuring bucket exists: {e}")
    
    def upload_file(self, local_path: str, object_name: str) -> tuple[str, int]:
        """Upload file to storage and return (object_name, file_size)"""
        try:
            file_size = os.path.getsize(local_path)
            self.client.fput_object(
                settings.MINIO_BUCKET,
                object_name,
                local_path
            )
            return object_name, file_size
        except S3Error as e:
            raise Exception(f"Failed to upload to storage: {e}")
    
    def download_file(self, object_name: str, local_path: str):
        """Download file from storage"""
        try:
            self.client.fget_object(
                settings.MINIO_BUCKET,
                object_name,
                local_path
            )
        except S3Error as e:
            raise Exception(f"Failed to download from storage: {e}")
    
    def delete_file(self, object_name: str):
        """Delete file from storage"""
        try:
            self.client.remove_object(settings.MINIO_BUCKET, object_name)
        except S3Error as e:
            print(f"Error deleting file: {e}")
    
    def get_presigned_url(self, object_name: str, expires: int = 3600) -> str:
        """Generate a presigned URL for downloading a file (expires in 1 hour by default)"""
        try:
            from datetime import timedelta
            import re
            
            # Generate presigned URL using internal endpoint
            url = self.client.presigned_get_object(
                settings.MINIO_BUCKET,
                object_name,
                expires=timedelta(seconds=expires)
            )
            
            # Replace the host in the URL with the external URL
            # Parse and replace: http://minio:9000 -> http://localhost:9010
            pattern = r'(https?://)[^/]+(/.+)'
            replacement = f'{settings.MINIO_EXTERNAL_URL}\\2'
            url = re.sub(pattern, replacement, url)
            
            return url
        except S3Error as e:
            raise Exception(f"Failed to generate download URL: {e}")


class BackupService:
    def __init__(self):
        self.storage = StorageService()
    
    def create_backup(self, profile: BackupProfile, backup_id: int) -> tuple[str, int]:
        """
        Create a database backup and upload to storage.
        Returns (s3_path, file_size) on success, raises Exception on failure.
        """
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        temp_dir = "/tmp/restoredb_backups"
        os.makedirs(temp_dir, exist_ok=True)
        
        # Determine file extension
        ext = "dump" if profile.database_type == DatabaseType.POSTGRESQL else "sql"
        temp_file = f"{temp_dir}/backup_{backup_id}_{timestamp}.{ext}"
        
        try:
            # Perform the backup
            if profile.database_type == DatabaseType.POSTGRESQL:
                self._backup_postgresql(profile, temp_file)
            elif profile.database_type in [DatabaseType.MYSQL, DatabaseType.MARIADB]:
                self._backup_mysql(profile, temp_file)
            else:
                raise Exception(f"Unsupported database type: {profile.database_type}")
            
            # Compress if enabled
            if profile.compression:
                compressed_file = f"{temp_file}.gz"
                with open(temp_file, 'rb') as f_in:
                    with gzip.open(compressed_file, 'wb') as f_out:
                        f_out.writelines(f_in)
                os.remove(temp_file)
                temp_file = compressed_file
            
            # Upload to storage
            s3_key = f"backups/{profile.id}/{backup_id}_{timestamp}.{ext}" + (".gz" if profile.compression else "")
            s3_path, file_size = self.storage.upload_file(temp_file, s3_key)
            
            # Clean up temp file
            os.remove(temp_file)
            
            return s3_path, file_size
            
        except Exception as e:
            # Clean up on failure
            if os.path.exists(temp_file):
                os.remove(temp_file)
            raise e
    
    def _backup_postgresql(self, profile: BackupProfile, output_file: str):
        """Backup PostgreSQL database using pg_dump"""
        password = decrypt_password(profile.encrypted_password)
        
        env = os.environ.copy()
        env['PGPASSWORD'] = password
        
        cmd = [
            'pg_dump',
            '-h', profile.host,
            '-p', str(profile.port),
            '-U', profile.username,
            '-d', profile.database_name,
            '-F', 'c',  # Custom format
            '-f', output_file
        ]
        
        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        
        if result.returncode != 0:
            raise Exception(f"pg_dump failed: {result.stderr}")
    
    def _backup_mysql(self, profile: BackupProfile, output_file: str):
        """Backup MySQL/MariaDB database using mysqldump"""
        password = decrypt_password(profile.encrypted_password)
        
        cmd = [
            'mysqldump',
            '-h', profile.host,
            '-P', str(profile.port),
            '-u', profile.username,
            f'-p{password}',
            '--skip-ssl',  # Skip SSL verification (MariaDB client syntax)
            profile.database_name,
            '--result-file', output_file
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        if result.returncode != 0:
            raise Exception(f"mysqldump failed: {result.stderr}")
    
    def create_backup_sync(self, db, backup, profile):
        """
        Synchronous backup creation for scheduler (updates backup record directly)
        """
        from app.models import BackupStatus
        
        try:
            backup.status = BackupStatus.IN_PROGRESS
            backup.started_at = datetime.utcnow()
            db.commit()
            
            # Perform backup
            file_path, file_size = self.create_backup(profile, backup.id)
            
            # Update backup record
            backup.status = BackupStatus.COMPLETED
            backup.file_path = file_path
            backup.file_size = file_size
            backup.completed_at = datetime.utcnow()
            db.commit()
            
        except Exception as e:
            backup.status = BackupStatus.FAILED
            backup.error_message = str(e)
            backup.completed_at = datetime.utcnow()
            db.commit()
            raise


storage_service = StorageService()
backup_service = BackupService()
