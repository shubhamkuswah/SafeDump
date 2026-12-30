from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.models import User
from app.schemas import AlertStatusResponse, AlertTestResponse
from app.services.alert_service import alert_service

router = APIRouter(prefix="/api/alerts", tags=["Alerts"])


@router.get("/status", response_model=AlertStatusResponse)
async def get_alert_status(current_user: User = Depends(get_current_user)):
    """Return configured alert channel status without exposing secret URLs or credentials."""
    return alert_service.get_status()


@router.post("/test", response_model=AlertTestResponse)
async def send_test_alert(current_user: User = Depends(get_current_user)):
    """Send a test notification to all configured alert channels."""
    status = alert_service.get_status()
    if not status["webhook_configured"] and not status["email_configured"]:
        return AlertTestResponse(
            configured=False,
            results={},
            message="No alert channels configured. Set ALERT_WEBHOOK_URL or SMTP_* + ALERT_EMAIL_TO in .env.",
        )

    results = alert_service.send_alert(
        title="Test Notification",
        message="SafeDump failure alerts are configured and working.",
        details={"Triggered by": current_user.username},
    )
    all_ok = all(v == "sent" for v in results.values())
    return AlertTestResponse(
        configured=True,
        results=results,
        message="Test alert sent successfully." if all_ok else "One or more alert channels failed.",
    )
