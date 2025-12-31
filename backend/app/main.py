from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.database import engine, Base
from app.routers import auth, backups, profiles, restores

# Create database tables
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="RestoreDB API",
    description="Database backup and restore platform",
    version="0.1.0"
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
app.include_router(profiles.router, prefix="/api/profiles", tags=["Backup Profiles"])
app.include_router(backups.router, prefix="/api/backups", tags=["Backups"])
app.include_router(restores.router, prefix="/api/restores", tags=["Restores"])

@app.get("/")
async def root():
    return {
        "message": "RestoreDB API",
        "version": "0.1.0",
        "docs": "/docs"
    }

@app.get("/health")
async def health():
    return {"status": "healthy"}
