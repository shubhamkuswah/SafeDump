"""
Multi-version PostgreSQL client selection helper.

Automatically detects the target PostgreSQL server major version and picks the
matching (or nearest compatible newer) pg_dump / pg_restore / psql binary installed
under /usr/lib/postgresql/<major>/bin/.
"""
import glob
import logging
import os
import re
import subprocess
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)

_PG_LIB_ROOT = "/usr/lib/postgresql"


def get_installed_pg_versions() -> List[int]:
    """Return sorted list of installed PostgreSQL client major versions."""
    versions: List[int] = []
    for path in glob.glob(f"{_PG_LIB_ROOT}/*/bin/pg_dump"):
        parts = path.split(os.sep)
        try:
            ver = int(parts[-3])
            versions.append(ver)
        except (IndexError, ValueError):
            continue
    return sorted(set(versions))


def select_pg_binary(tool: str, server_major: Optional[int] = None) -> str:
    """
    Pick the best installed binary path for `tool` (pg_dump, pg_restore, psql).
    Rules:
      1. Exact major version match when available.
      2. Nearest newer major version (newer pg_dump supports older servers).
      3. Highest installed major version.
      4. Bare `tool` on PATH when no versioned installs exist.
    """
    installed = get_installed_pg_versions()
    if not installed:
        return tool

    chosen: Optional[int] = None
    if server_major is not None:
        if server_major in installed:
            chosen = server_major
        else:
            newer = [v for v in installed if v > server_major]
            chosen = newer[0] if newer else installed[-1]
    else:
        chosen = installed[-1]

    candidate = f"{_PG_LIB_ROOT}/{chosen}/bin/{tool}"
    return candidate if os.path.isfile(candidate) else tool


def parse_server_major_version(version_num_str: str) -> Optional[int]:
    """Parse PostgreSQL `SHOW server_version_num;` output (e.g. '170004' -> 17)."""
    match = re.search(r"\b(\d{5,6})\b", version_num_str or "")
    if not match:
        return None
    return int(match.group(1)) // 10000


def detect_pg_server_major_version(
    host: str,
    port: int,
    database: str,
    username: str,
    password: str,
    timeout: int = 8,
) -> Tuple[Optional[int], Optional[str]]:
    """
    Connect briefly with psql to detect the remote PostgreSQL server major version.
    Returns (major_version, full_version_string) or (None, None) on failure.
    """
    psql_bin = select_pg_binary("psql")
    env = os.environ.copy()
    env["PGPASSWORD"] = password
    env["PGCONNECT_TIMEOUT"] = "5"

    try:
        res = subprocess.run(
            [
                psql_bin,
                "-h", host,
                "-p", str(port),
                "-U", username,
                "-d", database,
                "-t", "-A", "-c",
                "SELECT current_setting('server_version_num'), current_setting('server_version');",
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if res.returncode != 0:
            return None, None
        line = res.stdout.strip().splitlines()[0] if res.stdout.strip() else ""
        if "|" in line:
            num_part, ver_part = line.split("|", 1)
            return parse_server_major_version(num_part), ver_part.strip()
        return parse_server_major_version(line), None
    except Exception as exc:
        logger.debug("Could not detect PG server version for %s:%s: %s", host, port, exc)
        return None, None
