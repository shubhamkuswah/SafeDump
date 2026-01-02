from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = "postgresql://restoredb:restoredb123@localhost:5432/restoredb"
    
    # Storage Provider
    STORAGE_PROVIDER: str = "minio"  # "minio" or "s3"
    
    # MinIO/S3
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_EXTERNAL_URL: str = "http://localhost:9010"  # External URL for download links
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin123"
    MINIO_BUCKET: str = "backups"
    MINIO_USE_SSL: bool = False
    
    # Security
    SECRET_KEY: str = "your-secret-key-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480  # 8 hours
    
    # CORS
    CORS_ORIGINS: str = "http://localhost:4000"  # Comma-separated list of allowed origins
    
    class Config:
        env_file = ".env"
    
    @property
    def is_using_s3(self) -> bool:
        """Check if using AWS S3 instead of MinIO"""
        return self.STORAGE_PROVIDER.lower() == "s3" or "s3.amazonaws.com" in self.MINIO_ENDPOINT.lower()

settings = Settings()
