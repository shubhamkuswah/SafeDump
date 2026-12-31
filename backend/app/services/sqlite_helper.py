"""
Zero-dependency SQLite backup, integrity check, and atomic restore adapter.

Uses Python's built-in `sqlite3` online backup API so live databases (including WAL mode)
can be snapshotted consistently without corrupting the source file.
"""
import os
import sqlite3
import tempfile
from typing import Any, Dict


def _validate_sqlite_path(db_path: str) -> str:
    cleaned = (db_path or "").strip()
    if not cleaned or "\x00" in cleaned:
        raise ValueError("Invalid SQLite database file path.")
    return cleaned


def test_sqlite_connection(db_path: str) -> Dict[str, Any]:
    """Open a SQLite database read-only and report version and table count."""
    path = _validate_sqlite_path(db_path)
    if not os.path.isfile(path):
        return {"success": False, "message": f"SQLite file not found: {path}"}
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
        try:
            version = conn.execute("SELECT sqlite_version()").fetchone()[0]
            tables = conn.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchone()[0]
        finally:
            conn.close()
        return {
            "success": True,
            "message": f"Connection successful (SQLite {version} · {tables} table(s))",
            "server_version": version,
        }
    except Exception as exc:
        return {"success": False, "message": f"SQLite connection failed: {exc}"}


def backup_sqlite_database(db_path: str, output_file: str) -> None:
    """Create a consistent snapshot using sqlite3's online backup API."""
    path = _validate_sqlite_path(db_path)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"SQLite database file not found: {path}")

    src = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    dst = sqlite3.connect(output_file, timeout=30)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def inspect_sqlite_backup(sqlite_file: str) -> Dict[str, Any]:
    """Run `PRAGMA integrity_check` and gather table/index counts."""
    if not os.path.isfile(sqlite_file):
        return {"valid": False, "error": "SQLite backup file not found.", "tables": 0}
    try:
        conn = sqlite3.connect(f"file:{sqlite_file}?mode=ro", uri=True, timeout=15)
        try:
            check_rows = [r[0] for r in conn.execute("PRAGMA integrity_check").fetchall()]
            is_ok = len(check_rows) == 1 and str(check_rows[0]).lower() == "ok"
            if not is_ok:
                return {
                    "valid": False,
                    "error": f"PRAGMA integrity_check failed: {'; '.join(map(str, check_rows[:5]))}",
                    "tables": 0,
                }
            tables = int(
                conn.execute(
                    "SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchone()[0]
            )
            indexes = int(
                conn.execute(
                    "SELECT count(*) FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%'"
                ).fetchone()[0]
            )
            views = int(
                conn.execute("SELECT count(*) FROM sqlite_master WHERE type='view'").fetchone()[0]
            )
            return {
                "valid": True,
                "integrity": "ok",
                "tables": tables,
                "indexes": indexes,
                "views": views,
            }
        finally:
            conn.close()
    except Exception as exc:
        return {"valid": False, "error": f"SQLite inspection failed: {exc}", "tables": 0}


def restore_sqlite_database(sqlite_file: str, target_path: str) -> None:
    """Restore a SQLite backup safely into `target_path` via temp file + atomic replace."""
    dest = _validate_sqlite_path(target_path)
    summary = inspect_sqlite_backup(sqlite_file)
    if not summary.get("valid"):
        raise RuntimeError(f"SQLite backup failed integrity check: {summary.get('error')}")

    parent_dir = os.path.dirname(os.path.abspath(dest))
    os.makedirs(parent_dir, exist_ok=True)

    fd, tmp_dest = tempfile.mkstemp(prefix="safedump_sqlite_restore_", suffix=".db", dir=parent_dir)
    os.close(fd)
    try:
        target_mode = 0o644
        if os.path.exists(dest):
            try:
                target_mode = os.stat(dest).st_mode & 0o777
            except OSError:
                pass
        src = sqlite3.connect(f"file:{sqlite_file}?mode=ro", uri=True, timeout=30)
        dst = sqlite3.connect(tmp_dest, timeout=30)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        os.chmod(tmp_dest, target_mode)
        os.replace(tmp_dest, dest)
    except Exception:
        if os.path.exists(tmp_dest):
            try:
                os.remove(tmp_dest)
            except OSError:
                pass
        raise
