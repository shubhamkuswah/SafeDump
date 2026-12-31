from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import Base, engine
from app.migrations import run_migrations
from app.routers import (
    alerts,
    audit,
    auth,
    backups,
    dashboard,
    destinations,
    health,
    metrics,
    profiles,
    restores,
    security,
    tokens,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_production_settings()
    Base.metadata.create_all(bind=engine)
    run_migrations()

    scheduler_service = None
    if settings.RUN_SCHEDULER_IN_API:
        from app.services.scheduler_service import scheduler_service as sched

        scheduler_service = sched
        scheduler_service.load_scheduled_backups()
        scheduler_service.start_retention_cleanup_job()
    yield
    if scheduler_service is not None:
        scheduler_service.shutdown()


app = FastAPI(
    title="SafeDump API",
    description="Automated, verified database backup and restore platform",
    version="0.9.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
app.include_router(profiles.router, prefix="/api/profiles", tags=["Backup Profiles"])
app.include_router(backups.router, prefix="/api/backups", tags=["Backups"])
app.include_router(restores.router, prefix="/api/restores", tags=["Restores"])
app.include_router(dashboard.router, prefix="/api/dashboard", tags=["Dashboard"])
app.include_router(alerts.router)
app.include_router(audit.router)
app.include_router(tokens.router)
app.include_router(destinations.router)
app.include_router(security.router)
app.include_router(health.router)
app.include_router(metrics.router)


@app.get("/")
async def root():
    return {
        "message": "SafeDump API",
        "version": "0.9.0",
        "docs": "/docs",
    }


@app.get("/health")
async def liveness():
    """Public liveness probe for container orchestration."""
    return {"status": "healthy"}
