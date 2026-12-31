"""
Shared encryption keyring for zero-downtime key rotation.

Reads `ENCRYPTION_KEYS` (comma-separated `<key_id>:<key_value>` pairs; the first entry
is the active primary key used for new encryptions). Falls back cleanly to single
`ENCRYPTION_KEY` (or dev-derived `SECRET_KEY`) when `ENCRYPTION_KEYS` is unset.
"""
import base64
import hashlib
from typing import Dict, List, Tuple

from app.config import settings


def _derive_dev_fernet_key(secret: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest()).decode("utf-8")


def parse_keyring() -> Tuple[str, str, Dict[str, str], bool]:
    """
    Return `(primary_key_id, primary_key_str, all_keys_by_id, rotation_enabled)`.
    """
    raw_multi = (settings.ENCRYPTION_KEYS or "").strip()
    if raw_multi:
        keys: Dict[str, str] = {}
        order: List[str] = []
        for item in raw_multi.split(","):
            entry = item.strip()
            if not entry:
                continue
            if ":" not in entry:
                raise ValueError(
                    "Invalid ENCRYPTION_KEYS entry: expected '<key_id>:<fernet_key>'."
                )
            key_id, key_val = entry.split(":", 1)
            key_id = key_id.strip()
            key_val = key_val.strip()
            if not key_id or len(key_id) > 32 or not key_val:
                raise ValueError(f"Invalid key entry for id '{key_id}' in ENCRYPTION_KEYS.")
            if key_id not in keys:
                order.append(key_id)
            keys[key_id] = key_val

        if not order:
            raise ValueError("ENCRYPTION_KEYS was set but contained no valid keys.")

        # Also keep legacy ENCRYPTION_KEY readable if it wasn't listed explicitly
        if settings.ENCRYPTION_KEY and settings.ENCRYPTION_KEY not in keys.values():
            keys.setdefault("legacy", settings.ENCRYPTION_KEY)
            order.append("legacy")

        primary_id = order[0]
        return primary_id, keys[primary_id], keys, True

    if settings.ENCRYPTION_KEY:
        return "default", settings.ENCRYPTION_KEY, {"default": settings.ENCRYPTION_KEY}, False

    derived = _derive_dev_fernet_key(settings.SECRET_KEY)
    return "dev", derived, {"dev": derived}, False


def get_keyring_status() -> dict:
    """Return non-secret keyring metadata safe to display in the UI."""
    primary_id, _, keys, rotation_enabled = parse_keyring()
    return {
        "active_key_id": primary_id,
        "key_ids": list(keys.keys()),
        "key_count": len(keys),
        "rotation_enabled": rotation_enabled,
    }
