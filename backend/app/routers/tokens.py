from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth import ALLOWED_API_SCOPES, generate_api_token, get_current_user
from app.database import get_db
from app.models import ApiToken, User
from app.schemas import ApiTokenCreate, ApiTokenCreatedResponse, ApiTokenResponse
from app.services.audit_service import log_audit

router = APIRouter(prefix="/api/tokens", tags=["API Tokens"])


def _reject_api_token_management(request: Request) -> None:
    """API tokens can only be created/revoked from an interactive JWT session."""
    if getattr(request.state, "api_token_scopes", None) is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="API tokens cannot manage other API tokens. Sign in with your account.",
        )


def _to_response(tok: ApiToken) -> ApiTokenResponse:
    return ApiTokenResponse(
        id=tok.id,
        name=tok.name,
        token_prefix=tok.token_prefix,
        scopes=[s.strip() for s in (tok.scopes or "").split(",") if s.strip()],
        expires_at=tok.expires_at,
        last_used_at=tok.last_used_at,
        revoked_at=tok.revoked_at,
        created_at=tok.created_at,
    )


@router.get("", response_model=List[ApiTokenResponse])
async def list_tokens(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List active and revoked API tokens owned by the current user (prefixes only)."""
    _reject_api_token_management(request)
    rows = (
        db.query(ApiToken)
        .filter(ApiToken.user_id == current_user.id)
        .order_by(ApiToken.created_at.desc(), ApiToken.id.desc())
        .all()
    )
    return [_to_response(t) for t in rows]


@router.post("", response_model=ApiTokenCreatedResponse, status_code=status.HTTP_201_CREATED)
async def create_token(
    request: Request,
    payload: ApiTokenCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a scoped API token for CI/CD automation. Plaintext token is returned only once."""
    _reject_api_token_management(request)

    invalid = [s for s in payload.scopes if s not in ALLOWED_API_SCOPES]
    if invalid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid scope(s): {', '.join(invalid)}. Allowed: {', '.join(ALLOWED_API_SCOPES)}",
        )
    scopes = sorted(set(payload.scopes)) or ["backups:read"]

    plaintext, prefix, digest = generate_api_token()
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)
        if payload.expires_in_days
        else None
    )

    row = ApiToken(
        user_id=current_user.id,
        name=payload.name.strip(),
        token_prefix=prefix,
        token_hash=digest,
        scopes=",".join(scopes),
        expires_at=expires_at,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    log_audit(
        db,
        action="token.create",
        resource_type="settings",
        resource_id=row.id,
        user=current_user,
        summary=f"Created API token '{row.name}' ({row.token_prefix}…)",
        details={"scopes": scopes, "expires_in_days": payload.expires_in_days},
    )

    return ApiTokenCreatedResponse(
        **_to_response(row).model_dump(),
        token=plaintext,
    )


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_token(
    request: Request,
    token_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke an API token immediately."""
    _reject_api_token_management(request)
    row = (
        db.query(ApiToken)
        .filter(ApiToken.id == token_id, ApiToken.user_id == current_user.id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="API token not found")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        db.commit()
        log_audit(
            db,
            action="token.revoke",
            resource_type="settings",
            resource_id=row.id,
            user=current_user,
            summary=f"Revoked API token '{row.name}' ({row.token_prefix}…)",
        )
    return None
