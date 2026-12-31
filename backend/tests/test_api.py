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
from app.models import Backup, BackupProfile, BackupStatus, DatabaseType, Restore, RestoreStatus  # noqa: E402
from app.services import job_runner  # noqa: E402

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


def test_health_includes_worker_queue_and_stateless_dashboard(client: TestClient):
    headers = _auth_headers(client)

    # Create a scheduled profile so dashboard computes next run statelessly via CronTrigger
    res = client.post(
        "/api/profiles",
        headers=headers,
        json={
            "name": "Scheduled PG",
            "database_type": "postgresql",
            "host": "db.internal",
            "port": 5432,
            "database_name": "appdb",
            "username": "postgres",
            "password": "secret",
            "schedule_cron": "0 4 * * *",
        },
    )
    assert res.status_code == 201

    health = client.get("/api/health", headers=headers)
    assert health.status_code == 200
    worker = health.json()["worker"]
    assert worker["status"] == "healthy"
    assert worker["details"]["mode"] in ("in-process", "dedicated-worker")
    assert worker["details"]["pending_jobs"] == 0
    assert worker["details"]["running_jobs"] == 0

    stats = client.get("/api/dashboard/stats", headers=headers)
    assert stats.status_code == 200
    scheduled = stats.json()["next_scheduled_backups"]
    assert len(scheduled) == 1
    assert scheduled[0]["profile_name"] == "Scheduled PG"
    assert scheduled[0]["next_run"]


def test_worker_job_runner_claims_and_executes_jobs(client: TestClient, monkeypatch):
    headers = _auth_headers(client)
    monkeypatch.setattr(job_runner, "SessionLocal", TestingSessionLocal)

    # Empty queues return False
    assert job_runner.process_one_pending_job() is False

    prof_res = client.post(
        "/api/profiles",
        headers=headers,
        json={
            "name": "Worker Test PG",
            "database_type": "postgresql",
            "host": "db.internal",
            "port": 5432,
            "database_name": "appdb",
            "username": "postgres",
            "password": "secret",
            "auto_verify": False,
        },
    )
    profile_id = prof_res.json()["id"]

    # Seed a pending backup and verify atomic claim + execution
    db = TestingSessionLocal()
    backup = Backup(profile_id=profile_id, status=BackupStatus.PENDING)
    db.add(backup)
    db.commit()
    backup_id = backup.id
    db.close()

    with patch("app.services.job_runner.backup_service.create_backup_with_metadata") as mock_create:
        mock_create.return_value = {
            "file_path": "backups/1/job.dump.gz",
            "file_size": 2048,
            "checksum": "b" * 64,
            "storage_destination_id": None,
            "replica_destination_id": None,
            "replica_file_path": None,
            "replica_status": None,
            "replica_error": None,
            "object_lock_until": None,
            "object_lock_mode": None,
        }
        assert job_runner.process_one_pending_job() is True

    db = TestingSessionLocal()
    refreshed_backup = db.query(Backup).filter(Backup.id == backup_id).first()
    assert refreshed_backup.status == BackupStatus.COMPLETED
    assert refreshed_backup.file_path == "backups/1/job.dump.gz"
    assert refreshed_backup.file_size == 2048
    assert refreshed_backup.checksum == "b" * 64
    assert refreshed_backup.started_at is not None
    assert refreshed_backup.completed_at is not None

    # Seed a pending restore with encrypted password and verify it completes & clears target_password
    from app.auth import encrypt_password

    restore = Restore(
        backup_id=backup_id,
        status=RestoreStatus.PENDING,
        target_host="db.internal",
        target_port=5432,
        target_database="restored_appdb",
        target_username="postgres",
        target_password=encrypt_password("transient-secret"),
    )
    db.add(restore)
    db.commit()
    restore_id = restore.id
    db.close()

    with patch("app.services.job_runner.restore_service.restore_backup") as mock_restore:
        assert job_runner.process_one_pending_job() is True
        mock_restore.assert_called_once()
        assert mock_restore.call_args.kwargs["target_password"] == "transient-secret"

    db = TestingSessionLocal()
    refreshed_restore = db.query(Restore).filter(Restore.id == restore_id).first()
    assert refreshed_restore.status == RestoreStatus.COMPLETED
    assert refreshed_restore.target_password is None
    assert refreshed_restore.completed_at is not None
    db.close()

    # Queue is empty again
    assert job_runner.process_one_pending_job() is False


def test_audit_log_retention_preview_and_scheduled_verify(client: TestClient, monkeypatch):
    from datetime import datetime, timedelta, timezone

    headers = _auth_headers(client)
    monkeypatch.setattr(job_runner, "SessionLocal", TestingSessionLocal)

    # Create profile with retention=7 and verify_schedule_cron
    res = client.post(
        "/api/profiles",
        headers=headers,
        json={
            "name": "Audit & Verify PG",
            "database_type": "postgresql",
            "host": "db.internal",
            "port": 5432,
            "database_name": "appdb",
            "username": "postgres",
            "password": "secret",
            "retention_days": 7,
            "verify_schedule_cron": "0 6 * * 0",
        },
    )
    assert res.status_code == 201
    profile_id = res.json()["id"]

    # Dashboard reports next_scheduled_verifications statelessly
    stats = client.get("/api/dashboard/stats", headers=headers)
    assert stats.status_code == 200
    assert len(stats.json()["next_scheduled_verifications"]) == 1
    assert stats.json()["next_scheduled_verifications"][0]["mode"] == "archive"

    # Seed one old backup (eligible for retention) and one recent backup
    db = TestingSessionLocal()
    old_b = Backup(
        profile_id=profile_id,
        status=BackupStatus.COMPLETED,
        file_path="backups/1/old.dump.gz",
        file_size=4096,
        created_at=datetime.now(timezone.utc) - timedelta(days=15),
    )
    new_b = Backup(
        profile_id=profile_id,
        status=BackupStatus.COMPLETED,
        file_path="backups/1/new.dump.gz",
        file_size=2048,
        created_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    db.add_all([old_b, new_b])
    db.commit()
    old_id, new_id = old_b.id, new_b.id
    db.close()

    # Retention preview should select only the 15-day-old backup
    preview = client.get("/api/backups/retention-preview", headers=headers)
    assert preview.status_code == 200
    pdata = preview.json()
    assert pdata["total_backups"] == 1
    assert pdata["total_bytes"] == 4096
    assert pdata["profiles"][0]["candidates"][0]["id"] == old_id

    prof_preview = client.get(f"/api/profiles/{profile_id}/retention-preview", headers=headers)
    assert prof_preview.status_code == 200
    assert prof_preview.json()["total_backups"] == 1

    # Scheduled verify runs against the latest completed backup (new_b)
    seen_backup_ids = []

    def _fake_dry_run(bkp, _prof, target=None, db=None):
        seen_backup_ids.append(bkp.id)
        return {
            "passed": True,
            "mode": "archive",
            "checksum_verified": True,
            "encrypted": False,
            "table_count": 3,
            "summary": {"tables": 3},
            "message": "ok",
        }

    with patch("app.services.job_runner.restore_service.dry_run_restore", side_effect=_fake_dry_run):
        res_verify = job_runner.execute_scheduled_verify(profile_id)
        assert res_verify is not None
        assert res_verify["passed"] is True
        assert seen_backup_ids == [new_id]

    # Audit log should include profile.create and backup.scheduled_verify
    audit = client.get("/api/audit?limit=25", headers=headers)
    assert audit.status_code == 200
    actions = {item["action"] for item in audit.json()["items"]}
    assert "profile.create" in actions
    assert "backup.scheduled_verify" in actions

    # Resource filter works
    filtered = client.get("/api/audit?resource_type=backup", headers=headers)
    assert filtered.status_code == 200
    assert all(item["resource_type"] == "backup" for item in filtered.json()["items"])


def test_api_tokens_metrics_manual_cleanup_and_audit_export(client: TestClient, monkeypatch):
    from datetime import datetime, timedelta, timezone

    headers = _auth_headers(client)

    # Create profile with Healthchecks heartbeat URL
    prof_res = client.post(
        "/api/profiles",
        headers=headers,
        json={
            "name": "Metrics PG",
            "database_type": "postgresql",
            "host": "db.internal",
            "port": 5432,
            "database_name": "appdb",
            "username": "postgres",
            "password": "secret",
            "retention_days": 7,
            "heartbeat_url": "https://hc-ping.com/secret-uuid-1234",
        },
    )
    assert prof_res.status_code == 201
    pdata = prof_res.json()
    profile_id = pdata["id"]
    assert pdata["heartbeat_configured"] is True
    assert "secret-uuid-1234" not in (pdata["heartbeat_url_preview"] or "")

    # Scoped API token: backups:read + metrics:read only
    tok_res = client.post(
        "/api/tokens",
        headers=headers,
        json={"name": "CI Reader", "scopes": ["backups:read", "metrics:read"], "expires_in_days": 30},
    )
    assert tok_res.status_code == 201
    raw_token = tok_res.json()["token"]
    tok_id = tok_res.json()["id"]
    assert raw_token.startswith("sfd_")
    tok_headers = {"Authorization": f"Bearer {raw_token}"}

    # Listing returns prefix only, never plaintext
    listed = client.get("/api/tokens", headers=headers)
    assert listed.status_code == 200
    assert raw_token not in listed.text
    assert listed.json()[0]["token_prefix"] == raw_token[:12]

    # Allowed scope works, missing scope is 403, token management is 403
    assert client.get("/api/backups", headers=tok_headers).status_code == 200
    assert client.post("/api/backups", headers=tok_headers, json={"profile_id": profile_id}).status_code == 403
    assert client.get("/api/tokens", headers=tok_headers).status_code == 403

    # Metrics endpoint works with token & enforces METRICS_TOKEN when set
    monkeypatch.setattr("app.routers.metrics.settings.METRICS_TOKEN", "prom-secret-xyz")
    assert client.get("/metrics").status_code == 401
    m_res = client.get("/metrics", headers={"Authorization": "Bearer prom-secret-xyz"})
    assert m_res.status_code == 200
    assert 'safedump_build_info{version="0.9.0"} 1' in m_res.text
    assert "safedump_worker_queue_jobs" in m_res.text
    assert client.get("/metrics", headers=tok_headers).status_code == 200

    # Revoke token -> immediate 401
    assert client.delete(f"/api/tokens/{tok_id}", headers=headers).status_code == 204
    assert client.get("/api/backups", headers=tok_headers).status_code == 401

    # Seed expired backup and run manual retention cleanup
    db = TestingSessionLocal()
    old_b = Backup(
        profile_id=profile_id,
        status=BackupStatus.COMPLETED,
        file_path="backups/1/expired.dump.gz",
        file_size=5120,
        created_at=datetime.now(timezone.utc) - timedelta(days=30),
    )
    db.add(old_b)
    db.commit()
    db.close()

    with patch("app.services.backup_service.storage_service.delete_file") as mock_del:
        clean_res = client.post("/api/backups/retention-cleanup", headers=headers)
        assert clean_res.status_code == 200
        assert clean_res.json()["deleted_count"] == 1
        assert clean_res.json()["freed_bytes"] == 5120
        mock_del.assert_called_once_with("backups/1/expired.dump.gz")

    # Audit export CSV & JSON
    csv_res = client.get("/api/audit/export?format=csv", headers=headers)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "retention.cleanup" in csv_res.text
    assert "token.create" in csv_res.text

    json_res = client.get("/api/audit/export?format=json", headers=headers)
    assert json_res.status_code == 200
    exported_actions = {row["action"] for row in json_res.json()}
    assert {"retention.cleanup", "token.create", "token.revoke"}.issubset(exported_actions)


def test_destinations_object_lock_and_key_rotation(client: TestClient, monkeypatch):
    from datetime import datetime, timedelta, timezone

    k1 = Fernet.generate_key().decode("utf-8")
    k2 = Fernet.generate_key().decode("utf-8")
    monkeypatch.setattr("app.services.keyring.settings.ENCRYPTION_KEYS", f"k1:{k1}")

    headers = _auth_headers(client)

    # Create primary & secondary (with Object Lock) destinations
    d1 = client.post(
        "/api/destinations",
        headers=headers,
        json={
            "name": "Local MinIO",
            "provider": "minio",
            "endpoint": "minio:9000",
            "bucket": "primary-bucket",
            "use_ssl": False,
            "access_key": "AKIA12345678",
            "secret_key": "super-secret-one",
        },
    )
    assert d1.status_code == 201
    assert "super-secret-one" not in d1.text
    d1_id = d1.json()["id"]

    d2 = client.post(
        "/api/destinations",
        headers=headers,
        json={
            "name": "Off-site R2 Locked",
            "provider": "r2",
            "endpoint": "acct.r2.cloudflarestorage.com",
            "bucket": "immutable-backups",
            "use_ssl": True,
            "access_key": "R2KEY999999",
            "secret_key": "super-secret-two",
            "object_lock_enabled": True,
            "object_lock_mode": "COMPLIANCE",
            "object_lock_days": 30,
        },
    )
    assert d2.status_code == 201
    d2_id = d2.json()["id"]

    # Create profile wired for 3-2-1 replication
    prof_res = client.post(
        "/api/profiles",
        headers=headers,
        json={
            "name": "3-2-1 PG",
            "database_type": "postgresql",
            "host": "db.internal",
            "port": 5432,
            "database_name": "appdb",
            "username": "postgres",
            "password": "pg-secret-password",
            "retention_days": 7,
            "primary_destination_id": d1_id,
            "secondary_destination_id": d2_id,
        },
    )
    assert prof_res.status_code == 201
    profile_id = prof_res.json()["id"]

    # Seed an OLD backup that is protected by S3 Object Lock
    db = TestingSessionLocal()
    locked_b = Backup(
        profile_id=profile_id,
        status=BackupStatus.COMPLETED,
        file_path="backups/1/locked.dump.gz.enc",
        file_size=4096,
        storage_destination_id=d1_id,
        replica_destination_id=d2_id,
        replica_status="completed",
        object_lock_mode="COMPLIANCE",
        object_lock_until=datetime.now(timezone.utc) + timedelta(days=20),
        created_at=datetime.now(timezone.utc) - timedelta(days=30),
    )
    db.add(locked_b)
    db.commit()
    locked_id = locked_b.id
    db.close()

    # Retention preview skips Object-Locked backups
    prev = client.get("/api/backups/retention-preview", headers=headers)
    assert prev.status_code == 200
    assert prev.json()["total_backups"] == 0

    # Manual delete on locked backup or its profile returns 409 Conflict
    assert client.delete(f"/api/backups/{locked_id}", headers=headers).status_code == 409
    assert client.delete(f"/api/profiles/{profile_id}", headers=headers).status_code == 409

    # Rotate key to k2, keeping k1 readable, and re-encrypt all credentials via API
    monkeypatch.setattr("app.services.keyring.settings.ENCRYPTION_KEYS", f"k2:{k2},k1:{k1}")
    kstatus = client.get("/api/security/keyring", headers=headers)
    assert kstatus.status_code == 200
    assert kstatus.json()["active_key_id"] == "k2"
    assert kstatus.json()["rotation_enabled"] is True

    reenc = client.post("/api/security/reencrypt-credentials", headers=headers)
    assert reenc.status_code == 200
    assert reenc.json()["reencrypted_count"] >= 5  # profile pwd + 2 destinations * (ak+sk)

    # Second run is a no-op
    reenc2 = client.post("/api/security/reencrypt-credentials", headers=headers)
    assert reenc2.status_code == 200
    assert reenc2.json()["reencrypted_count"] == 0

    # Verify rotated credentials decrypt cleanly with ONLY k2
    monkeypatch.setattr("app.services.keyring.settings.ENCRYPTION_KEYS", f"k2:{k2}")
    monkeypatch.setattr("app.services.keyring.settings.ENCRYPTION_KEY", "")
    listed = client.get("/api/destinations", headers=headers)
    assert listed.status_code == 200
    assert listed.json()[0]["access_key_preview"].startswith("AKIA")
