"""
Failure notification service using Python stdlib only (no extra dependencies).
Supports generic/Slack/Discord webhooks and SMTP email alerts.
"""
import json
import logging
import smtplib
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Dict, List

from app.config import settings

logger = logging.getLogger(__name__)


def _format_webhook_payload(webhook_url: str, title: str, message: str, details: Dict[str, str]) -> dict:
    """Format payload for Discord, Slack, or generic JSON webhooks."""
    lines = [f"**{title}**" if "discord" in webhook_url.lower() else f"*{title}*", message]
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
        headers={"Content-Type": "application/json", "User-Agent": "SafeDump/0.3.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        if resp.status >= 400:
            raise RuntimeError(f"Webhook returned HTTP {resp.status}")


def _send_email(title: str, message: str, details: Dict[str, str]) -> None:
    recipients: List[str] = [r.strip() for r in settings.ALERT_EMAIL_TO.split(",") if r.strip()]
    if not recipients:
        raise ValueError("ALERT_EMAIL_TO has no valid recipients")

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
    def webhook_configured(self) -> bool:
        return bool(settings.ALERT_WEBHOOK_URL.strip())

    @property
    def email_configured(self) -> bool:
        return bool(settings.SMTP_HOST.strip() and settings.ALERT_EMAIL_TO.strip())

    def get_status(self) -> dict:
        webhook_hint = ""
        if self.webhook_configured:
            url = settings.ALERT_WEBHOOK_URL.strip()
            if "discord" in url.lower():
                webhook_hint = "Discord webhook"
            elif "slack" in url.lower():
                webhook_hint = "Slack webhook"
            else:
                webhook_hint = "Custom webhook"

        return {
            "webhook_configured": self.webhook_configured,
            "webhook_type": webhook_hint or None,
            "email_configured": self.email_configured,
            "email_recipient_count": (
                len([r for r in settings.ALERT_EMAIL_TO.split(",") if r.strip()])
                if self.email_configured
                else 0
            ),
        }

    def send_alert(self, title: str, message: str, details: Dict[str, str] | None = None) -> Dict[str, str]:
        """Dispatch alert to all configured channels. Returns per-channel status strings."""
        safe_details = details or {}
        results: Dict[str, str] = {}

        if self.webhook_configured:
            try:
                _send_webhook(settings.ALERT_WEBHOOK_URL.strip(), title, message, safe_details)
                results["webhook"] = "sent"
            except Exception as exc:
                logger.warning("Failed to send webhook alert: %s", exc)
                results["webhook"] = f"failed: {exc}"

        if self.email_configured:
            try:
                _send_email(title, message, safe_details)
                results["email"] = "sent"
            except Exception as exc:
                logger.warning("Failed to send email alert: %s", exc)
                results["email"] = f"failed: {exc}"

        return results


alert_service = AlertService()
