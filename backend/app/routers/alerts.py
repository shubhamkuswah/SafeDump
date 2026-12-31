from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import encrypt_password, get_current_user
from app.database import get_db
from app.models import User, UserAlertSettings
from app.schemas import (
    AlertStatusResponse,
    AlertTestResponse,
    UserAlertSettingsResponse,
    UserAlertSettingsUpdate,
)
from app.services.alert_service import alert_service
from app.services.audit_service import log_audit

router = APIRouter(prefix="/api/alerts", tags=["Alerts"])


@router.get("/status", response_model=AlertStatusResponse)
async def get_alert_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return effective alert channel status for the current user."""
    return alert_service.get_status(db=db, user_id=current_user.id)


@router.get("/settings", response_model=UserAlertSettingsResponse)
async def get_alert_settings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return per-user alert settings (webhook URLs are always masked)."""
    return alert_service.get_user_settings_response(db=db, user_id=current_user.id)


@router.put("/settings", response_model=UserAlertSettingsResponse)
async def update_alert_settings(
    payload: UserAlertSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create or update per-user alert settings."""
    if payload.webhook_url and payload.webhook_url.strip():
        url = payload.webhook_url.strip()
        if not (url.startswith("https://") or url.startswith("http://")):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Webhook URL must start with http:// or https://",
            )

    cfg = (
        db.query(UserAlertSettings)
        .filter(UserAlertSettings.user_id == current_user.id)
        .first()
    )
    if cfg is None:
        cfg = UserAlertSettings(user_id=current_user.id)
        db.add(cfg)

    cfg.webhook_enabled = payload.webhook_enabled
    if payload.clear_webhook:
        cfg.webhook_url_encrypted = None
        cfg.webhook_enabled = False
    elif payload.webhook_url and payload.webhook_url.strip():
        cfg.webhook_url_encrypted = encrypt_password(payload.webhook_url.strip())

    cfg.email_enabled = payload.email_enabled
    cfg.alert_email_to = payload.alert_email_to.strip() or None
    cfg.notify_on_backup_failure = payload.notify_on_backup_failure
    cfg.notify_on_restore_failure = payload.notify_on_restore_failure
    cfg.notify_on_verify_failure = payload.notify_on_verify_failure

    db.commit()
    db.refresh(cfg)
    log_audit(
        db,
        action="alerts.update",
        resource_type="settings",
        user=current_user,
        summary="Updated per-user alert settings",
        details={
            "webhook_enabled": cfg.webhook_enabled,
            "email_enabled": cfg.email_enabled,
            "clear_webhook": payload.clear_webhook,
        },
    )
    return alert_service.get_user_settings_response(db=db, user_id=current_user.id)


@router.post("/test", response_model=AlertTestResponse)
async def send_test_alert(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Send a test notification to all active alert channels for the current user."""
    st = alert_service.get_status(db=db, user_id=current_user.id)
    if not st["webhook_configured"] and not st["email_configured"]:
        return AlertTestResponse(
            configured=False,
            results={},
            message="No alert channels configured. Enable a webhook or email in Settings.",
        )

    results = alert_service.send_user_alert(
        db=db,
        user_id=current_user.id,
        event_kind="test",
        title="Test Notification",
        message="SafeDump failure alerts are configured and working.",
        details={"Triggered by": current_user.username},
    )
    all_ok = bool(results) and all(v == "sent" for v in results.values())
    return AlertTestResponse(
        configured=True,
        results=results,
        message="Test alert sent successfully." if all_ok else "One or more alert channels failed.",
    )
