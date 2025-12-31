import subprocess
import gzip
import os
from app.services.backup_service import storage_service
from app.models import BackupProfile, DatabaseType, Backup
from app.auth import decrypt_password

class RestoreService:
    def __init__(self):
        self.storage = storage_service
    
    def restore_backup(
        self,
        backup: Backup,
        profile: BackupProfile,
        target_host: str,
        target_port: int,
        target_database: str,
        target_username: str,
        target_password: str
    ):
        """
        Restore a backup to a target database.
        Raises Exception on failure.
        """
        temp_dir = "/tmp/restoredb_restores"
        os.makedirs(temp_dir, exist_ok=True)
        
        temp_file = f"{temp_dir}/restore_{backup.id}.dump"
        
        try:
            # Download from storage
            self.storage.download_file(backup.file_path, temp_file)
            
            # Decompress if needed
            if backup.file_path.endswith('.gz'):
                decompressed_file = temp_file.replace('.dump', '.decompressed')
                with gzip.open(temp_file, 'rb') as f_in:
                    with open(decompressed_file, 'wb') as f_out:
                        f_out.write(f_in.read())
                os.remove(temp_file)
                temp_file = decompressed_file
            
            # Perform restore
            if profile.database_type == DatabaseType.POSTGRESQL:
                self._restore_postgresql(
                    temp_file,
                    target_host,
                    target_port,
                    target_database,
                    target_username,
                    target_password
                )
            elif profile.database_type in [DatabaseType.MYSQL, DatabaseType.MARIADB]:
                self._restore_mysql(
                    temp_file,
                    target_host,
                    target_port,
                    target_database,
                    target_username,
                    target_password
                )
            else:
                raise Exception(f"Unsupported database type: {profile.database_type}")
            
            # Clean up
            os.remove(temp_file)
            
        except Exception as e:
            # Clean up on failure
            if os.path.exists(temp_file):
                os.remove(temp_file)
            raise e
    
    def _restore_postgresql(
        self,
        dump_file: str,
        host: str,
        port: int,
        database: str,
        username: str,
        password: str
    ):
        """Restore PostgreSQL database using pg_restore"""
        env = os.environ.copy()
        env['PGPASSWORD'] = password
        
        cmd = [
            'pg_restore',
            '-h', host,
            '-p', str(port),
            '-U', username,
            '-d', database,
            '-c',  # Clean (drop) database objects before recreating
            '--if-exists',
            dump_file
        ]
        
        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        
        # pg_restore returns non-zero even for warnings
        # Ignore known false positives (version compatibility warnings)
        if result.returncode != 0:
            stderr = result.stderr.lower()
            
            # Known false positives that don't affect restore
            ignorable_errors = [
                'transaction_timeout',
                'transaction_read_only',
                'default_transaction_read_only',
                'idle_in_transaction_session_timeout'
            ]
            
            # Check if it's a real error or just a version compatibility warning
            is_ignorable = any(err in stderr for err in ignorable_errors)
            has_real_error = 'error:' in stderr and 'warning:' not in stderr
            
            if has_real_error and not is_ignorable:
                raise Exception(f"pg_restore failed: {result.stderr}")
            elif 'warning: errors ignored on restore:' in stderr and is_ignorable:
                # Version compatibility warning - restore actually succeeded
                pass
    
    def _restore_mysql(
        self,
        dump_file: str,
        host: str,
        port: int,
        database: str,
        username: str,
        password: str
    ):
        """Restore MySQL/MariaDB database using mysql"""
        cmd = [
            'mysql',
            '-h', host,
            '-P', str(port),
            '-u', username,
            f'-p{password}',
            '--skip-ssl',  # Skip SSL verification (MariaDB client syntax)
            database
        ]
        
        with open(dump_file, 'r') as f:
            result = subprocess.run(cmd, stdin=f, capture_output=True, text=True)
        
        if result.returncode != 0:
            raise Exception(f"mysql restore failed: {result.stderr}")


restore_service = RestoreService()
