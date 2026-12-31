"""
MongoDB client helper utilities.

Uses a mode-0600 temporary YAML config file for mongodump/mongorestore so database
passwords never appear on process command lines (`ps`), and uses pymongo for fast
ping/version detection, collection counting, and BSON archive header inspection.
"""
import contextlib
import logging
import os
import struct
import tempfile
from typing import Dict, Iterator, Optional, Tuple

from bson import decode as bson_decode
from pymongo import MongoClient
from pymongo.errors import PyMongoError

logger = logging.getLogger(__name__)

# Official mongodump --archive magic bytes (little-endian uint32 0x8199e26d).
MONGO_ARCHIVE_MAGIC = struct.pack("<I", 0x8199E26D)
_ARCHIVE_TERMINATOR = struct.pack("<i", -1)


@contextlib.contextmanager
def mongo_password_config(password: str) -> Iterator[str]:
    """Yield a temporary mode-0600 YAML config file containing the MongoDB password."""
    fd, path = tempfile.mkstemp(prefix="safedump_mongo_", suffix=".yaml")
    try:
        escaped = password.replace("\\", "\\\\").replace('"', '\\"')
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(f'password: "{escaped}"\n')
        os.chmod(path, 0o600)
        yield path
    finally:
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError as exc:
                logger.warning("Failed to remove temp mongo config '%s': %s", path, exc)


def _connect_with_auth_fallback(
    host: str,
    port: int,
    database: str,
    username: str,
    password: str,
    timeout_ms: int = 5000,
) -> Tuple[MongoClient, str]:
    """
    Connect to MongoDB, trying authSource='admin' first (standard for Docker/root users)
    and falling back to the target database itself.
    """
    candidates = ["admin"] if database == "admin" else ["admin", database]
    last_error: Optional[Exception] = None

    for auth_source in candidates:
        client = MongoClient(
            host=host,
            port=int(port),
            username=username or None,
            password=password or None,
            authSource=auth_source if username else None,
            serverSelectionTimeoutMS=timeout_ms,
            connectTimeoutMS=timeout_ms,
        )
        try:
            client.admin.command("ping")
            return client, auth_source
        except PyMongoError as exc:
            client.close()
            last_error = exc

    raise RuntimeError(f"MongoDB connection failed: {last_error}")


def detect_mongo_auth_source(
    host: str,
    port: int,
    database: str,
    username: str,
    password: str,
) -> Tuple[str, Optional[str]]:
    """Return (auth_source, server_version) by pinging MongoDB."""
    client, auth_source = _connect_with_auth_fallback(host, port, database, username, password)
    try:
        info = client.admin.command("buildInfo")
        version = info.get("version")
        return auth_source, str(version) if version else None
    finally:
        client.close()


def test_mongo_connection(
    host: str,
    port: int,
    database: str,
    username: str,
    password: str,
) -> dict:
    """Test MongoDB connectivity without modifying data."""
    try:
        auth_source, version = detect_mongo_auth_source(host, port, database, username, password)
        ver_label = f"MongoDB {version}" if version else "MongoDB"
        return {
            "success": True,
            "message": f"Connection successful ({ver_label} · authSource: {auth_source})",
            "server_version": version,
            "selected_client": "mongodump",
        }
    except Exception as exc:
        return {"success": False, "message": str(exc)}


def count_mongo_collections(
    host: str,
    port: int,
    database: str,
    username: str,
    password: str,
) -> int:
    """Count non-system collections in a MongoDB database."""
    client, _ = _connect_with_auth_fallback(host, port, database, username, password)
    try:
        names = client[database].list_collection_names()
        return len([n for n in names if not n.startswith("system.")])
    finally:
        client.close()


def parse_mongo_archive_summary(archive_path: str) -> Dict[str, object]:
    """
    Validate a `mongodump --archive` file header and count archived databases/collections.
    Reads the magic header and BSON prelude documents without loading collection data.
    """
    size = os.path.getsize(archive_path)
    if size < 4:
        return {
            "valid": False,
            "tables": 0,
            "collections": 0,
            "databases": 0,
            "error": "MongoDB archive file is empty or truncated.",
        }

    collections = []
    databases = set()
    version = None

    with open(archive_path, "rb") as f:
        magic = f.read(4)
        if magic != MONGO_ARCHIVE_MAGIC:
            return {
                "valid": False,
                "tables": 0,
                "collections": 0,
                "databases": 0,
                "error": "Invalid MongoDB archive header (magic bytes mismatch).",
            }

        # Read prelude BSON header document (archive format version).
        len_bytes = f.read(4)
        if len(len_bytes) == 4:
            (doc_len,) = struct.unpack("<i", len_bytes)
            if 5 <= doc_len <= 1024 * 1024:
                raw_doc = len_bytes + f.read(doc_len - 4)
                if len(raw_doc) == doc_len:
                    try:
                        hdr = bson_decode(raw_doc)
                        version = hdr.get("version")
                    except Exception:
                        pass

        # Read collection metadata BSON documents until terminator (-1) or EOF.
        for _ in range(10000):
            peek = f.read(4)
            if len(peek) < 4 or peek == _ARCHIVE_TERMINATOR:
                break
            (doc_len,) = struct.unpack("<i", peek)
            if doc_len < 5 or doc_len > 16 * 1024 * 1024:
                break
            raw_doc = peek + f.read(doc_len - 4)
            if len(raw_doc) != doc_len:
                break
            try:
                meta = bson_decode(raw_doc)
            except Exception:
                break
            if "collection" in meta and "db" in meta:
                db_name = str(meta["db"])
                coll_name = str(meta["collection"])
                databases.add(db_name)
                collections.append(f"{db_name}.{coll_name}")
            else:
                # Reached first data block header.
                break

    return {
        "valid": True,
        "archive_version": version,
        "databases": len(databases),
        "collections": len(collections),
        "tables": len(collections),  # Alias for consistent UI table/collection count
        "size_bytes": size,
    }
