"""
Dead-man's switch heartbeat pings for Healthchecks.io, Uptime Kuma, and generic push URLs.

Uses only the Python standard library (`urllib.request`) with strict scheme checks and
short timeouts so slow or unreachable monitoring endpoints never break backup execution.
"""
import logging
import urllib.parse
import urllib.request
from typing import Optional

logger = logging.getLogger(__name__)


def validate_heartbeat_url(url: str) -> str:
    cleaned = (url or "").strip()
    if not (cleaned.startswith("https://") or cleaned.startswith("http://")):
        raise ValueError("Heartbeat URL must start with http:// or https://")
    return cleaned


def mask_heartbeat_url(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    parsed = urllib.parse.urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return "configured"
    return f"{parsed.scheme}://{parsed.netloc}/…"


def build_heartbeat_target(url: str, success: bool, error: str = "") -> str:
    """Adapt push URL for Healthchecks.io (`/fail`) and Uptime Kuma (`?status=down`) conventions."""
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower()
    path = parsed.path

    # Uptime Kuma push monitor convention
    if "/api/push/" in path:
        params = dict(urllib.parse.parse_qsl(parsed.query, keep_blank_values=True))
        params["status"] = "up" if success else "down"
        if not success and error:
            params["msg"] = error[:120]
        elif success:
            params["msg"] = "OK"
        return urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode(params)))

    # Healthchecks.io convention
    if "hc-ping.com" in host or "/ping/" in path:
        if success:
            return url
        clean_path = path.rstrip("/") + "/fail"
        return urllib.parse.urlunparse(parsed._replace(path=clean_path))

    # Generic push URL: ping only on success (caller skips failure unless HC/Kuma)
    return url


def send_heartbeat_ping(url: str, *, success: bool, error: str = "", timeout: int = 10) -> bool:
    """Send a best-effort heartbeat ping. Returns True if HTTP 2xx was received."""
    if not url:
        return False
    parsed = urllib.parse.urlparse(url)
    is_hc_or_kuma = (
        "hc-ping.com" in parsed.netloc.lower()
        or "/ping/" in parsed.path
        or "/api/push/" in parsed.path
    )
    if not success and not is_hc_or_kuma:
        return False

    target = build_heartbeat_target(url, success=success, error=error)
    try:
        req = urllib.request.Request(
            target,
            method="GET",
            headers={"User-Agent": "SafeDump-Heartbeat/0.8"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ok = 200 <= resp.status < 300
            if not ok:
                logger.warning("Heartbeat ping returned HTTP %s for %s", resp.status, mask_heartbeat_url(url))
            return ok
    except Exception as exc:
        logger.warning("Heartbeat ping failed for %s: %s", mask_heartbeat_url(url), exc)
        return False
