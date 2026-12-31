"""
Failure notification service using Python stdlib only (no extra dependencies).
Supports per-user UI settings (with Fernet-encrypted webhooks) and global .env fallbacks
for Slack, Discord, generic JSON webhooks, and SMTP email alerts.
"""
import json
import logging
import smtplib
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Dict, List, Optional

from app.auth import decrypt_password
from app.config import settings
from app.models import UserAlertSettings

logger = logging.getLogger(__name__)


def classify_webhook_type(url: str) -> Optional[str]:
    if not url:
        return None
    lower = url.lower()
    if "discord.com/api/webhooks" in lower or "discordapp.com/api/webhooks" in lower:
        return "Discord webhook"
    if "hooks.slack.com" in lower:
        return "Slack webhook"
    return "Custom webhook"


def mask_webhook_url(url: str) -> Optional[str]:
    """Return a non-secret preview (scheme://host/...) of a webhook URL."""
    if not url:
        return None
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}/…"
    except Exception:
        pass
    return "configured"


def _format_webhook_payload(webhook_url: str, title: str, message: str, details: Dict[str, str]) -> dict:
    """Format payload for Discord, Slack, or generic JSON webhooks."""
    is_discord = "discord" in webhook_url.lower()
    lines = [f"**{title}**" if is_discord else f"*{title}*", message]
    for key, value in details.items():
        lines.append(f"- {key}: {value}")
    text = "\n".join(lines)

    lower = webhook_url.lower()
    if "discord.com/api/webhooks" in lower or "discordapp.com/api/webhooks" in lower:
        return {"content": text}

    return {
        "text": text,
        "event": title,
        "message": message,
        "details": details,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def _send_webhook(webhook_url: str, title: str, message: str, details: Dict[str, str]) -> None:
    payload = _format_webhook_payload(webhook_url, title, message, details)
    req = urllib.request.Request(
        webhook_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "SafeDump/0.5.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        if resp.status >= 400:
            raise RuntimeError(f"Webhook returned HTTP {resp.status}")


def _send_email(recipients_raw: str, title: str, message: str, details: Dict[str, str]) -> None:
    recipients: List[str] = [r.strip() for r in recipients_raw.split(",") if r.strip()]
    if not recipients:
        raise ValueError("No valid email recipients configured")

    body_lines = [title, "=" * len(title), "", message, ""]
    for key, value in details.items():
        body_lines.append(f"{key}: {value}")
    body_lines.append(f"\nTimestamp (UTC): {datetime.now(timezone.utc).isoformat()}")

    msg = EmailMessage()
    msg["Subject"] = f"[SafeDump] {title}"
    msg["From"] = settings.SMTP_FROM or settings.SMTP_USERNAME or "safedump@localhost"
    msg["To"] = ", ".join(recipients)
    msg.set_content("\n".join(body_lines))

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
        if settings.SMTP_USE_TLS:
            smtp.starttls()
        if settings.SMTP_USERNAME:
            smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
        smtp.send_message(msg)


class AlertService:
    @property
    def smtp_configured(self) -> bool:
        return bool(settings.SMTP_HOST.strip())

    @property
    def env_webhook_configured(self) -> bool:
        return bool(settings.ALERT_WEBHOOK_URL.strip())

    @property
    def env_email_configured(self) -> bool:
        return bool(self.smtp_configured and settings.ALERT_EMAIL_TO.strip())

    def _resolve_channels(
        self,
        db=None,
        user_id: Optional[int] = None,
    ) -> dict:
        """Resolve effective webhook and email channels for a user (falling back to .env)."""
        user_cfg: Optional[UserAlertSettings] = None
        if db is not None and user_id is not None:
            user_cfg = (
                db.query(UserAlertSettings)
                .filter(UserAlertSettings.user_id == user_id)
                .first()
            )

        webhook_url: Optional[str] = None
        using_env_webhook = False
        email_to: Optional[str] = None
        using_env_email = False

        if user_cfg is not None:
            if user_cfg.webhook_enabled and user_cfg.webhook_url_encrypted:
                try:
                    webhook_url = decrypt_password(user_cfg.webhook_url_encrypted)
                except Exception as exc:
                    logger.warning("Failed to decrypt user %s webhook URL: %s", user_id, exc)
            elif not user_cfg.webhook_enabled and self.env_webhook_configured and not user_cfg.webhook_url_encrypted:
                webhook_url = settings.ALERT_WEBHOOK_URL.strip()
                using_env_webhook = True

            if user_cfg.email_enabled and user_cfg.alert_email_to and self.smtp_configured:
                email_to = user_cfg.alert_email_to.strip()
            elif not user_cfg.email_enabled and self.env_email_configured and not user_cfg.alert_email_to:
                email_to = settings.ALERT_EMAIL_TO.strip()
                using_env_email = True
        else:
            if self.env_webhook_configured:
                webhook_url = settings.ALERT_WEBHOOK_URL.strip()
                using_env_webhook = True
            if self.env_email_configured:
                email_to = settings.ALERT_EMAIL_TO.strip()
                using_env_email = True

        return {
            "user_cfg": user_cfg,
            "webhook_url": webhook_url,
            "using_env_webhook": using_env_webhook,
            "email_to": email_to,
            "using_env_email": using_env_email,
        }

    def get_status(self, db=None, user_id: Optional[int] = None) -> dict:
        resolved = self._resolve_channels(db=db, user_id=user_id)
        webhook_url = resolved["webhook_url"]
        email_to = resolved["email_to"]
        return {
            "webhook_configured": bool(webhook_url),
            "webhook_type": classify_webhook_type(webhook_url) if webhook_url else None,
            "email_configured": bool(email_to),
            "email_recipient_count": (
                len([r for r in email_to.split(",") if r.strip()]) if email_to else 0
            ),
        }

    def get_user_settings_response(self, db, user_id: int) -> dict:
        resolved = self._resolve_channels(db=db, user_id=user_id)
        user_cfg: Optional[UserAlertSettings] = resolved["user_cfg"]

        decrypted_user_webhook = None
        if user_cfg and user_cfg.webhook_url_encrypted:
            try:
                decrypted_user_webhook = decrypt_password(user_cfg.webhook_url_encrypted)
            except Exception:
                decrypted_user_webhook = None

        effective_webhook = decrypted_user_webhook or resolved["webhook_url"]
        return {
            "webhook_enabled": bool(user_cfg.webhook_enabled) if user_cfg else False,
            "webhook_configured": bool(decrypted_user_webhook),
            "webhook_url_preview": mask_webhook_url(effective_webhook) if effective_webhook else None,
            "webhook_type": classify_webhook_type(effective_webhook) if effective_webhook else None,
            "email_enabled": bool(user_cfg.email_enabled) if user_cfg else False,
            "alert_email_to": (user_cfg.alert_email_to or "") if user_cfg else "",
            "smtp_server_configured": self.smtp_configured,
            "notify_on_backup_failure": user_cfg.notify_on_backup_failure if user_cfg else True,
            "notify_on_restore_failure": user_cfg.notify_on_restore_failure if user_cfg else True,
            "notify_on_verify_failure": user_cfg.notify_on_verify_failure if user_cfg else True,
            "using_env_webhook_fallback": resolved["using_env_webhook"],
            "using_env_email_fallback": resolved["using_env_email"],
        }

    def send_user_alert(
        self,
        db,
        user_id: Optional[int],
        event_kind: str,
        title: str,
        message: str,
        details: Optional[Dict[str, str]] = None,
    ) -> Dict[str, str]:
        """Dispatch alert using per-user settings (with event filtering) or .env fallback."""
        resolved = self._resolve_channels(db=db, user_id=user_id)
        user_cfg: Optional[UserAlertSettings] = resolved["user_cfg"]

        # Respect per-event user toggles (except explicit test alerts).
        if user_cfg is not None and event_kind != "test":
            if event_kind == "backup_failure" and not user_cfg.notify_on_backup_failure:
                return {}
            if event_kind == "restore_failure" and not user_cfg.notify_on_restore_failure:
                return {}
            if event_kind == "verify_failure" and not user_cfg.notify_on_verify_failure:
                return {}

        return self._dispatch(resolved["webhook_url"], resolved["email_to"], title, message, details)

    def send_alert(self, title: str, message: str, details: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        """Dispatch alert using global .env channels only."""
        resolved = self._resolve_channels()
        return self._dispatch(resolved["webhook_url"], resolved["email_to"], title, message, details)

    def _dispatch(
        self,
        webhook_url: Optional[str],
        email_to: Optional[str],
        title: str,
        message: str,
        details: Optional[Dict[str, str]] = None,
    ) -> Dict[str, str]:
        safe_details = details or {}
        results: Dict[str, str] = {}

        if webhook_url:
            try:
                _send_webhook(webhook_url, title, message, safe_details)
                results["webhook"] = "sent"
            except Exception as exc:
                logger.warning("Failed to send webhook alert: %s", exc)
                results["webhook"] = f"failed: {exc}"

        if email_to and self.smtp_configured:
            try:
                _send_email(email_to, title, message, safe_details)
                results["email"] = "sent"
            except Exception as exc:
                logger.warning("Failed to send email alert: %s", exc)
                results["email"] = f"failed: {exc}"

        return results


alert_service = AlertService()
