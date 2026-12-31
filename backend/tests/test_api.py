import os
from unittest.mock import patch

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Configure isolated SQLite database BEFORE importing app modules
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_safedump.db")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pytest-only-32chars!")
os.environ.setdefault("ENCRYPTION_KEY", Fernet.generate_key().decode("utf-8"))

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Backup, BackupProfile, BackupStatus, DatabaseType  # noqa: E402

SQLALCHEMY_TEST_URL = "sqlite:///./test_safedump.db"
engine = create_engine(SQLALCHEMY_TEST_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_db] = override_get_db
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client():
    with patch("app.services.scheduler_service.scheduler_service.load_scheduled_backups"), patch(
        "app.services.scheduler_service.scheduler_service.start_retention_cleanup_job"
    ), patch("app.services.scheduler_service.scheduler_service.shutdown"):
        with TestClient(app) as test_client:
            yield test_client


def _auth_headers(client: TestClient) -> dict:
    client.post(
        "/api/auth/register",
        json={"email": "dev@example.com", "username": "devuser", "password": "strongpassword123"},
    )
    login_res = client.post(
        "/api/auth/login",
        data={"username": "devuser", "password": "strongpassword123"},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_endpoints_auth(client: TestClient):
    # Public liveness probe stays open
    assert client.get("/health").status_code == 200
    # Detailed health requires authentication
    assert client.get("/api/health").status_code == 401


def test_profile_lifecycle_and_backup_filters(client: TestClient):
    headers = _auth_headers(client)

    # Create profile with invalid cron -> 400
    bad = client.post(
        "/api/profiles",
        headers=headers,
        json={
            "name": "Bad Cron",
            "database_type": "postgresql",
            "host": "localhost",
            "port": 5432,
            "database_name": "appdb",
            "username": "postgres",
            "password": "secret",
            "schedule_cron": "not a cron",
        },
    )
    assert bad.status_code == 400

    # Create valid profile
    res = client.post(
        "/api/profiles",
        headers=headers,
        json={
            "name": "Prod Postgres",
            "database_type": "postgresql",
            "host": "db.internal",
            "port": 5432,
            "database_name": "appdb",
            "username": "postgres",
            "password": "secret",
            "schedule_cron": "0 2 * * *",
            "retention_days": 30,
        },
    )
    assert res.status_code == 201
    profile_id = res.json()["id"]

    # Pause, then update cron -> must remain paused
    assert client.post(f"/api/profiles/{profile_id}/pause", headers=headers).status_code == 200
    upd = client.put(
        f"/api/profiles/{profile_id}",
        headers=headers,
        json={"schedule_cron": "0 3 * * *"},
    )
    assert upd.status_code == 200
    assert upd.json()["is_paused"] is True

    # Seed backups directly to test pagination, server-side search, status filter, and notes PATCH
    db = TestingSessionLocal()
    b1 = Backup(
        profile_id=profile_id,
        status=BackupStatus.COMPLETED,
        file_path="backups/1/1.dump.gz",
        file_size=1234,
        checksum="a" * 64,
        notes="pre-release snapshot",
    )
    b2 = Backup(
        profile_id=profile_id,
        status=BackupStatus.FAILED,
        error_message="connection refused",
        notes="nightly run",
    )
    db.add_all([b1, b2])
    db.commit()
    b1_id = b1.id
    db.close()

    # Server-side status filter
    completed = client.get("/api/backups?status=completed", headers=headers)
    assert completed.status_code == 200
    assert completed.json()["total"] == 1
    assert completed.json()["items"][0]["id"] == b1_id

    # Server-side search filter
    search = client.get("/api/backups?search=pre-release", headers=headers)
    assert search.status_code == 200
    assert search.json()["total"] == 1

    # Notes PATCH via JSON body
    note_res = client.patch(
        f"/api/backups/{b1_id}/notes",
        headers=headers,
        json={"notes": "verified release snapshot"},
    )
    assert note_res.status_code == 200
    assert note_res.json()["notes"] == "verified release snapshot"

    # Verify backup checksum endpoint
    with patch("app.services.backup_service.backup_service.verify_backup") as mock_verify:
        mock_verify.return_value = (True, "a" * 64, "a" * 64, "SHA-256 checksum verified successfully.")
        verify_res = client.post(f"/api/backups/{b1_id}/verify", headers=headers)
        assert verify_res.status_code == 200
        assert verify_res.json()["verified"] is True

    # Dry-run restore validation endpoint
    with patch("app.services.restore_service.restore_service.dry_run_restore") as mock_dry_run:
        mock_dry_run.return_value = {
            "passed": True,
            "mode": "archive",
            "checksum_verified": True,
            "encrypted": False,
            "table_count": 4,
            "summary": {"tables": 4, "table_data": 4},
            "message": "Dry-run archive validation passed (4 table(s)).",
        }
        dry_res = client.post(f"/api/backups/{b1_id}/dry-run", headers=headers)
        assert dry_res.status_code == 200
        assert dry_res.json()["passed"] is True
        assert dry_res.json()["table_count"] == 4

    # Alerts endpoints (unconfigured by default in test env)
    alert_status = client.get("/api/alerts/status", headers=headers)
    assert alert_status.status_code == 200
    assert "webhook_configured" in alert_status.json()
    alert_test = client.post("/api/alerts/test", headers=headers)
    assert alert_test.status_code == 200

    # Per-user alert settings save, mask webhook, and clear
    save_alerts = client.put(
        "/api/alerts/settings",
        headers=headers,
        json={
            "webhook_enabled": True,
            "webhook_url": "https://hooks.slack.com/services/T123/B456/SECRETTOKEN",
            "email_enabled": True,
            "alert_email_to": "ops@example.com",
            "notify_on_backup_failure": True,
            "notify_on_restore_failure": False,
            "notify_on_verify_failure": True,
        },
    )
    assert save_alerts.status_code == 200
    data = save_alerts.json()
    assert data["webhook_configured"] is True
    assert "SECRETTOKEN" not in (data["webhook_url_preview"] or "")
    assert data["notify_on_restore_failure"] is False

    # Updating other fields with blank webhook preserves stored webhook
    keep_res = client.put(
        "/api/alerts/settings",
        headers=headers,
        json={
            "webhook_enabled": True,
            "webhook_url": "",
            "email_enabled": False,
            "alert_email_to": "",
            "notify_on_backup_failure": True,
            "notify_on_restore_failure": True,
            "notify_on_verify_failure": True,
        },
    )
    assert keep_res.status_code == 200
    assert keep_res.json()["webhook_configured"] is True

    # Clear webhook explicitly
    clr_res = client.put(
        "/api/alerts/settings",
        headers=headers,
        json={"webhook_enabled": False, "clear_webhook": True},
    )
    assert clr_res.status_code == 200
    assert clr_res.json()["webhook_configured"] is False

    # Delete profile cascades backups without FK errors
    with patch("app.services.backup_service.storage_service.delete_file"):
        del_res = client.delete(f"/api/profiles/{profile_id}", headers=headers)
        assert del_res.status_code == 204

    db = TestingSessionLocal()
    assert db.query(BackupProfile).count() == 0
    assert db.query(Backup).count() == 0
    db.close()
    assert DatabaseType.POSTGRESQL.value == "postgresql"
