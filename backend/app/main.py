from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from app.database import engine, Base
from app.routers import auth, backups, profiles, restores, dashboard, health
from app.migrations import run_migrations
from app.config import settings

# Create database tables
Base.metadata.create_all(bind=engine)

# Run migrations
run_migrations()

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Initialize scheduler
    from app.services.scheduler_service import scheduler_service
    scheduler_service.load_scheduled_backups()
    scheduler_service.start_retention_cleanup_job()
    yield
    # Shutdown: Stop scheduler
    scheduler_service.shutdown()

app = FastAPI(
    title="SafeDump API",
    description="Database backup and restore platform",
    version="0.1.0",
    lifespan=lifespan
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.CORS_ORIGINS.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
app.include_router(profiles.router, prefix="/api/profiles", tags=["Backup Profiles"])
app.include_router(backups.router, prefix="/api/backups", tags=["Backups"])
app.include_router(restores.router, prefix="/api/restores", tags=["Restores"])
app.include_router(dashboard.router, prefix="/api/dashboard", tags=["Dashboard"])
app.include_router(health.router, tags=["Health"])

@app.get("/")
async def root():
    return {
        "message": "SafeDump API",
        "version": "0.1.0",
        "docs": "/docs"
    }

@app.get("/health")
async def health():
    return {"status": "healthy"}
