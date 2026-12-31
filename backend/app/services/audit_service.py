"""Audit logging helper for recording user and worker actions safely (never stores secrets)."""
import json
import logging
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models import AuditLog, User

logger = logging.getLogger(__name__)


def log_audit(
    db: Session,
    action: str,
    resource_type: str,
    summary: str,
    *,
    user: Optional[User] = None,
    user_id: Optional[int] = None,
    username: Optional[str] = None,
    resource_id: Optional[int] = None,
    details: Optional[dict[str, Any]] = None,
    commit: bool = True,
) -> None:
    """Persist an audit log entry without breaking the caller on logging errors."""
    resolved_user_id = user.id if user is not None else user_id
    resolved_username = user.username if user is not None else (username or "system")
    if resolved_user_id is None:
        return

    try:
        entry = AuditLog(
            user_id=resolved_user_id,
            username=resolved_username[:64],
            action=action[:64],
            resource_type=resource_type[:32],
            resource_id=resource_id,
            summary=summary[:500],
            details=json.dumps(details) if details else None,
        )
        db.add(entry)
        if commit:
            db.commit()
    except Exception as exc:
        logger.warning("Failed to record audit log (%s): %s", action, exc)
        if commit:
            try:
                db.rollback()
            except Exception:
                pass
