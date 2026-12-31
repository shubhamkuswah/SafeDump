import base64
import hashlib
import os
import tempfile

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet

from app.auth import decrypt_password, encrypt_password
from app.config import Settings
from app.routers.audit import _safe_csv_cell
from app.services.alert_service import _format_webhook_payload, classify_webhook_type, mask_webhook_url
from app.services.backup_service import compute_file_sha256
from app.services.encryption_service import decrypt_file, decrypt_stream, encrypt_file
from app.services.heartbeat_service import build_heartbeat_target, mask_heartbeat_url, validate_heartbeat_url
from app.services.mongo_helper import MONGO_ARCHIVE_MAGIC, parse_mongo_archive_summary
from app.services.pg_client import parse_server_major_version, select_pg_binary
from app.services.redis_helper import (
    REDIS_SNAPSHOT_FORMAT,
    parse_redis_db_index,
    parse_redis_snapshot_summary,
)
from app.services.restore_service import (
    has_fatal_pg_restore_error,
    parse_mysql_dump_summary,
    parse_pg_toc_summary,
)
from app.services.sqlite_helper import (
    backup_sqlite_database,
    inspect_sqlite_backup,
    restore_sqlite_database,
)
from app.services.sqlite_helper import (
    test_sqlite_connection as check_sqlite_connection,
)


def test_fernet_round_trip(monkeypatch):
    key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setattr("app.auth.settings.ENCRYPTION_KEY", key)

    secret = "s3cr3t!P@ssw0rd"
    encrypted = encrypt_password(secret)

    assert encrypted.startswith("enc:")
    assert secret not in encrypted
    assert decrypt_password(encrypted) == secret


def test_legacy_base64_decrypt_fallback():
    legacy = base64.b64encode(b"legacy-pass").decode("utf-8")
    assert decrypt_password(legacy) == "legacy-pass"


def test_production_settings_validation():
    prod_insecure = Settings(APP_ENV="production", SECRET_KEY="your-secret-key-change-in-production")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        prod_insecure.validate_production_settings()

    prod_no_enc_key = Settings(APP_ENV="production", SECRET_KEY="x" * 40, ENCRYPTION_KEY="")
    with pytest.raises(RuntimeError, match="ENCRYPTION_KEY"):
        prod_no_enc_key.validate_production_settings()

    prod_valid = Settings(
        APP_ENV="production",
        SECRET_KEY="x" * 40,
        ENCRYPTION_KEY=Fernet.generate_key().decode("utf-8"),
    )
    prod_valid.validate_production_settings()

    # Empty string from docker-compose default must parse cleanly as None
    empty_ssl = Settings(S3_USE_SSL="", MINIO_USE_SSL=False)
    assert empty_ssl.S3_USE_SSL is None
    assert empty_ssl.storage_use_ssl is False


def test_streaming_aes_gcm_round_trip_and_tamper_detection(monkeypatch):
    key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setattr("app.services.keyring.settings.ENCRYPTION_KEY", key)
    monkeypatch.setattr("app.services.keyring.settings.ENCRYPTION_KEYS", "")

    # Multi-chunk payload (> 3 chunks at 1024-byte chunk size)
    payload = os.urandom(3500) + b"END_MARKER"

    with tempfile.TemporaryDirectory() as tmpdir:
        src = os.path.join(tmpdir, "plain.dump")
        enc = os.path.join(tmpdir, "plain.dump.enc")
        dec = os.path.join(tmpdir, "plain.dump.dec")

        with open(src, "wb") as f:
            f.write(payload)

        encrypt_file(src, enc, chunk_size=1024)
        with open(enc, "rb") as f:
            ciphertext = f.read()
        assert payload not in ciphertext
        assert ciphertext.startswith(b"SFDENC01")

        # File decrypt matches exactly
        decrypt_file(enc, dec)
        with open(dec, "rb") as f:
            assert f.read() == payload

        # Streaming decrypt (with arbitrary network chunk sizes) matches exactly
        def iter_bytes(data, step):
            for i in range(0, len(data), step):
                yield data[i : i + step]

        streamed = b"".join(decrypt_stream(iter_bytes(ciphertext, 137)))
        assert streamed == payload

        # Flipping a byte must raise InvalidTag
        tampered = bytearray(ciphertext)
        tampered[-1] ^= 0xFF
        tampered_path = os.path.join(tmpdir, "tampered.enc")
        with open(tampered_path, "wb") as f:
            f.write(tampered)
        with pytest.raises(InvalidTag):
            decrypt_file(tampered_path, dec)

        # Truncating the archive must fail
        trunc_path = os.path.join(tmpdir, "trunc.enc")
        with open(trunc_path, "wb") as f:
            f.write(ciphertext[:60])
        with pytest.raises(ValueError, match="truncated"):
            decrypt_file(trunc_path, dec)


def test_pg_restore_error_detection():
    benign = (
        'pg_restore: error: could not execute query: ERROR:  unrecognized configuration parameter "transaction_timeout"\n'
        "pg_restore: warning: errors ignored on restore: 1\n"
    )
    assert has_fatal_pg_restore_error(benign) is False

    mixed = (
        "pg_restore: error: could not execute query: ERROR:  permission denied for table users\n"
        "pg_restore: warning: errors ignored on restore: 1\n"
    )
    assert has_fatal_pg_restore_error(mixed) is True

    warning_only = "pg_restore: warning: schema public already exists\n"
    assert has_fatal_pg_restore_error(warning_only) is False


def test_parse_pg_toc_and_mysql_dump_summary():
    toc = """
; Archive created
200; 1259 16384 TABLE public users postgres
201; 1259 16390 TABLE public orders postgres
202; 0 16384 TABLE DATA public users postgres
203; 1259 16395 VIEW public active_users postgres
204; 1259 16400 INDEX public idx_users_email postgres
"""
    summary = parse_pg_toc_summary(toc)
    assert summary["tables"] == 2
    assert summary["table_data"] == 1
    assert summary["views"] == 1
    assert summary["indexes"] == 1

    with tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".sql") as tmp:
        tmp.write(
            "CREATE TABLE `users` (id INT);\n"
            "INSERT INTO `users` VALUES (1);\n"
            "CREATE TABLE `orders` (id INT);\n"
            "-- Dump completed on 2026-12-30\n"
        )
        sql_path = tmp.name

    try:
        mysql_summary = parse_mysql_dump_summary(sql_path)
        assert mysql_summary["tables"] == 2
        assert mysql_summary["inserts"] == 1
        assert mysql_summary["has_completion_marker"] is True
    finally:
        os.remove(sql_path)


def test_webhook_payload_formats():
    discord = _format_webhook_payload(
        "https://discord.com/api/webhooks/123/abc",
        "Backup Failed",
        "Something broke",
        {"Profile": "prod"},
    )
    assert "content" in discord
    assert "**Backup Failed**" in discord["content"]

    slack = _format_webhook_payload(
        "https://hooks.slack.com/services/T0/B0/XX",
        "Backup Failed",
        "Something broke",
        {"Profile": "prod"},
    )
    assert "text" in slack
    assert slack["event"] == "Backup Failed"


def test_compute_file_sha256():
    payload = b"safedump integrity check payload" * 1000
    expected = hashlib.sha256(payload).hexdigest()

    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        tmp.write(payload)
        tmp_path = tmp.name

    try:
        assert compute_file_sha256(tmp_path) == expected
    finally:
        os.remove(tmp_path)


def test_pg_client_version_selection(monkeypatch):
    assert parse_server_major_version("170004") == 17
    assert parse_server_major_version("140015") == 14
    assert parse_server_major_version("invalid") is None

    monkeypatch.setattr("app.services.pg_client.get_installed_pg_versions", lambda: [14, 15, 16, 17])
    monkeypatch.setattr("app.services.pg_client.os.path.isfile", lambda p: True)

    assert select_pg_binary("pg_dump", 14) == "/usr/lib/postgresql/14/bin/pg_dump"
    assert select_pg_binary("pg_restore", 17) == "/usr/lib/postgresql/17/bin/pg_restore"
    # Older server than installed -> pick nearest newer client
    assert select_pg_binary("pg_dump", 13) == "/usr/lib/postgresql/14/bin/pg_dump"
    # Unknown server version -> pick highest installed
    assert select_pg_binary("pg_restore", None) == "/usr/lib/postgresql/17/bin/pg_restore"


def test_mongo_archive_parser_and_alert_masking():
    import struct

    from bson import encode as bson_encode

    prelude = bson_encode({"version": "0.1"})
    coll_meta = bson_encode({"db": "shop", "collection": "users"})
    terminator = struct.pack("<i", -1)

    with tempfile.NamedTemporaryFile(delete=False, suffix=".archive") as tmp:
        tmp.write(MONGO_ARCHIVE_MAGIC + prelude + coll_meta + terminator)
        archive_path = tmp.name

    try:
        summary = parse_mongo_archive_summary(archive_path)
        assert summary["valid"] is True
        assert summary["databases"] == 1
        assert summary["collections"] == 1
        assert summary["tables"] == 1
    finally:
        os.remove(archive_path)

    with tempfile.NamedTemporaryFile(delete=False, suffix=".archive") as bad_tmp:
        bad_tmp.write(b"NOT_A_MONGO_ARCHIVE")
        bad_path = bad_tmp.name
    try:
        bad_summary = parse_mongo_archive_summary(bad_path)
        assert bad_summary["valid"] is False
    finally:
        os.remove(bad_path)

    assert mask_webhook_url("https://hooks.slack.com/services/T0/B0/SECRET") == "https://hooks.slack.com/…"
    assert classify_webhook_type("https://hooks.slack.com/services/T0/B0/SECRET") == "Slack webhook"
    assert classify_webhook_type("https://discord.com/api/webhooks/1/tok") == "Discord webhook"


def test_sqlite_backup_integrity_and_restore():
    import sqlite3

    with tempfile.TemporaryDirectory() as tmpdir:
        src = os.path.join(tmpdir, "src.db")
        bkp = os.path.join(tmpdir, "backup.sqlite")
        dst = os.path.join(tmpdir, "restored.db")

        conn = sqlite3.connect(src)
        conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("INSERT INTO users (name) VALUES ('alice'), ('bob')")
        conn.commit()
        conn.close()

        conn_info = check_sqlite_connection(src)
        assert conn_info["success"] is True
        assert "1 table(s)" in conn_info["message"]

        backup_sqlite_database(src, bkp)
        summary = inspect_sqlite_backup(bkp)
        assert summary["valid"] is True
        assert summary["integrity"] == "ok"
        assert summary["tables"] == 1

        restore_sqlite_database(bkp, dst)
        rconn = sqlite3.connect(dst)
        rows = rconn.execute("SELECT name FROM users ORDER BY id").fetchall()
        rconn.close()
        assert rows == [("alice",), ("bob",)]

        # Corrupt file must fail integrity check
        bad = os.path.join(tmpdir, "bad.sqlite")
        with open(bad, "wb") as f:
            f.write(b"not a sqlite db at all")
        assert inspect_sqlite_backup(bad)["valid"] is False


def test_redis_snapshot_parser_and_db_index():
    import json

    assert parse_redis_db_index("0") == 0
    assert parse_redis_db_index("db3") == 3
    assert parse_redis_db_index("") == 0
    with pytest.raises(ValueError):
        parse_redis_db_index("not_a_number")

    with tempfile.TemporaryDirectory() as tmpdir:
        snap = os.path.join(tmpdir, "redis.json")
        fake_dump = b"\x00\x05hello\x09\x00" + b"\x00" * 8
        with open(snap, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "format": REDIS_SNAPSHOT_FORMAT,
                    "db_index": 0,
                    "key_count": 1,
                    "types": {"string": 1},
                    "keys": [
                        {
                            "key_b64": base64.b64encode(b"greeting").decode("ascii"),
                            "type": "string",
                            "pttl_ms": 0,
                            "dump_b64": base64.b64encode(fake_dump).decode("ascii"),
                        }
                    ],
                },
                f,
            )
        summary = parse_redis_snapshot_summary(snap)
        assert summary["valid"] is True
        assert summary["keys"] == 1
        assert summary["types"] == {"string": 1}

        bad_snap = os.path.join(tmpdir, "bad.json")
        with open(bad_snap, "w", encoding="utf-8") as f:
            json.dump({"format": "wrong"}, f)
        assert parse_redis_snapshot_summary(bad_snap)["valid"] is False


def test_heartbeat_url_helpers_and_csv_neutralization():
    assert validate_heartbeat_url(" https://hc-ping.com/abc-123 ") == "https://hc-ping.com/abc-123"
    with pytest.raises(ValueError):
        validate_heartbeat_url("ftp://example.com/ping")

    assert mask_heartbeat_url("https://hc-ping.com/secret-uuid") == "https://hc-ping.com/…"

    # Healthchecks.io appends /fail on failure
    assert build_heartbeat_target("https://hc-ping.com/abc-123", success=True) == "https://hc-ping.com/abc-123"
    assert build_heartbeat_target("https://hc-ping.com/abc-123", success=False) == "https://hc-ping.com/abc-123/fail"

    # Uptime Kuma uses ?status=up|down
    kuma_fail = build_heartbeat_target("https://kuma.local/api/push/tok123?status=up", success=False, error="timeout")
    assert "status=down" in kuma_fail
    assert "msg=timeout" in kuma_fail

    # Formula injection neutralization on CSV export
    assert _safe_csv_cell("=CMD|' /C calc'!A0").startswith("'=CMD")
    assert _safe_csv_cell("+1+1") == "'+1+1"
    assert _safe_csv_cell("normal text") == "normal text"


def test_sfdenc02_keyring_rotation_and_credential_reencrypt(monkeypatch):
    from app.auth import needs_reencrypt

    k1 = Fernet.generate_key().decode("utf-8")
    k2 = Fernet.generate_key().decode("utf-8")

    # 1. Legacy single-key SFDENC01 archive + enc: credential created with k1
    monkeypatch.setattr("app.services.keyring.settings.ENCRYPTION_KEY", k1)
    monkeypatch.setattr("app.services.keyring.settings.ENCRYPTION_KEYS", "")
    old_cred = encrypt_password("db-pass-v1")
    assert old_cred.startswith("enc:")

    payload = b"rotation-payload-" * 200
    with tempfile.TemporaryDirectory() as tmpdir:
        src = os.path.join(tmpdir, "src.bin")
        v1_enc = os.path.join(tmpdir, "v1.enc")
        v2_k1_enc = os.path.join(tmpdir, "v2_k1.enc")
        v2_k2_enc = os.path.join(tmpdir, "v2_k2.enc")
        out = os.path.join(tmpdir, "out.bin")
        with open(src, "wb") as f:
            f.write(payload)

        encrypt_file(src, v1_enc, chunk_size=512)
        with open(v1_enc, "rb") as f:
            assert f.read(8) == b"SFDENC01"

        # 2. Switch to multi-key keyring starting with k1
        monkeypatch.setattr("app.services.keyring.settings.ENCRYPTION_KEYS", f"k1:{k1}")
        cred_k1 = encrypt_password("db-pass-v2")
        assert cred_k1.startswith("enc2:k1:")
        encrypt_file(src, v2_k1_enc, chunk_size=512)
        with open(v2_k1_enc, "rb") as f:
            assert f.read(8) == b"SFDENC02"

        # 3. Rotate active key to k2 while keeping k1 readable
        monkeypatch.setattr("app.services.keyring.settings.ENCRYPTION_KEYS", f"k2:{k2},k1:{k1}")
        assert decrypt_password(old_cred) == "db-pass-v1"
        assert decrypt_password(cred_k1) == "db-pass-v2"
        assert needs_reencrypt(old_cred) is True
        assert needs_reencrypt(cred_k1) is True

        cred_k2 = encrypt_password("db-pass-v2")
        assert cred_k2.startswith("enc2:k2:")
        assert needs_reencrypt(cred_k2) is False

        encrypt_file(src, v2_k2_enc, chunk_size=512)

        for path in (v1_enc, v2_k1_enc, v2_k2_enc):
            decrypt_file(path, out)
            with open(out, "rb") as f:
                assert f.read() == payload

            with open(path, "rb") as f:
                ct = f.read()

            def _iter(buf=ct):
                for i in range(0, len(buf), 113):
                    yield buf[i : i + 113]

            assert b"".join(decrypt_stream(_iter())) == payload
