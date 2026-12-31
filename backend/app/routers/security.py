from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth import decrypt_password, encrypt_password, get_current_user, needs_reencrypt
from app.database import get_db
from app.models import BackupProfile, StorageDestination, User, UserAlertSettings
from app.schemas import KeyringStatusResponse, ReencryptResponse
from app.services.audit_service import log_audit
from app.services.keyring import get_keyring_status

router = APIRouter(prefix="/api/security", tags=["Security"])


def _require_jwt(request: Request) -> None:
    if getattr(request.state, "api_token_scopes", None) is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Keyring operations require an interactive JWT session.",
        )


@router.get("/keyring", response_model=KeyringStatusResponse)
async def keyring_status(
    request: Request,
    current_user: User = Depends(get_current_user),
):
    """Return non-secret active encryption keyring metadata."""
    _require_jwt(request)
    return get_keyring_status()


@router.post("/reencrypt-credentials", response_model=ReencryptResponse)
async def reencrypt_credentials(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Re-encrypt all stored credentials for this user using the active primary key."""
    _require_jwt(request)
    status_info = get_keyring_status()
    count = 0

    for profile in db.query(BackupProfile).filter(BackupProfile.user_id == current_user.id).all():
        for field in ("encrypted_password", "verify_target_password_encrypted", "heartbeat_url_encrypted"):
            raw = getattr(profile, field, None)
            if raw and needs_reencrypt(raw):
                plain = decrypt_password(raw)
                setattr(profile, field, encrypt_password(plain))
                count += 1

    alert_cfg = db.query(UserAlertSettings).filter(UserAlertSettings.user_id == current_user.id).first()
    if alert_cfg and alert_cfg.webhook_url_encrypted and needs_reencrypt(alert_cfg.webhook_url_encrypted):
        alert_cfg.webhook_url_encrypted = encrypt_password(decrypt_password(alert_cfg.webhook_url_encrypted))
        count += 1

    for dest in db.query(StorageDestination).filter(StorageDestination.user_id == current_user.id).all():
        for field in ("access_key_encrypted", "secret_key_encrypted"):
            raw = getattr(dest, field, None)
            if raw and needs_reencrypt(raw):
                setattr(dest, field, encrypt_password(decrypt_password(raw)))
                count += 1

    db.commit()
    log_audit(
        db,
        action="security.reencrypt",
        resource_type="settings",
        user=current_user,
        summary=f"Re-encrypted {count} credential field(s) with key '{status_info['active_key_id']}'",
        details={"active_key_id": status_info["active_key_id"], "reencrypted_count": count},
    )
    return ReencryptResponse(
        active_key_id=status_info["active_key_id"],
        reencrypted_count=count,
        message=(
            f"Re-encrypted {count} credential field(s) with active key '{status_info['active_key_id']}'."
            if count > 0
            else f"All credentials already use active key '{status_info['active_key_id']}'."
        ),
    )
