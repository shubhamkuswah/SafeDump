from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth import decrypt_password, encrypt_password, enforce_scope, get_current_user
from app.database import get_db
from app.models import StorageDestination, User
from app.schemas import (
    StorageDestinationCreate,
    StorageDestinationResponse,
    StorageDestinationUpdate,
)
from app.services.audit_service import log_audit
from app.services.backup_service import StorageService

router = APIRouter(prefix="/api/destinations", tags=["Storage Destinations"])


def _mask_key(raw: str) -> str:
    if not raw:
        return "****"
    if len(raw) <= 4:
        return "****"
    return f"{raw[:4]}…{raw[-2:]}" if len(raw) > 8 else f"{raw[:3]}…"


def _serialize(dest: StorageDestination) -> StorageDestinationResponse:
    try:
        ak = decrypt_password(dest.access_key_encrypted)
        preview = _mask_key(ak)
    except Exception:
        preview = "configured"
    return StorageDestinationResponse(
        id=dest.id,
        name=dest.name,
        provider=dest.provider,
        endpoint=dest.endpoint,
        external_url=dest.external_url,
        bucket=dest.bucket,
        region=dest.region,
        use_ssl=bool(dest.use_ssl),
        access_key_preview=preview,
        object_lock_enabled=bool(dest.object_lock_enabled),
        object_lock_mode=dest.object_lock_mode,
        object_lock_days=int(dest.object_lock_days or 0),
        created_at=dest.created_at,
        updated_at=dest.updated_at,
    )


@router.get("", response_model=List[StorageDestinationResponse])
async def list_destinations(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_scope(request, "profiles:read")
    rows = (
        db.query(StorageDestination)
        .filter(StorageDestination.user_id == current_user.id)
        .order_by(StorageDestination.id.asc())
        .all()
    )
    return [_serialize(d) for d in rows]


@router.post("", response_model=StorageDestinationResponse, status_code=status.HTTP_201_CREATED)
async def create_destination(
    request: Request,
    payload: StorageDestinationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_scope(request, "profiles:write")
    dest = StorageDestination(
        user_id=current_user.id,
        name=payload.name.strip(),
        provider=payload.provider,
        endpoint=payload.endpoint.strip().replace("https://", "").replace("http://", "").rstrip("/"),
        external_url=(payload.external_url or "").strip() or None,
        bucket=payload.bucket.strip(),
        region=(payload.region or "").strip() or None,
        use_ssl=payload.use_ssl,
        access_key_encrypted=encrypt_password(payload.access_key.strip()),
        secret_key_encrypted=encrypt_password(payload.secret_key.strip()),
        object_lock_enabled=payload.object_lock_enabled,
        object_lock_mode=(payload.object_lock_mode or "GOVERNANCE") if payload.object_lock_enabled else None,
        object_lock_days=payload.object_lock_days if payload.object_lock_enabled else 0,
    )
    db.add(dest)
    db.commit()
    db.refresh(dest)
    log_audit(
        db,
        action="destination.create",
        resource_type="settings",
        resource_id=dest.id,
        user=current_user,
        summary=f"Created storage destination '{dest.name}' ({dest.provider}: {dest.bucket})",
        details={"provider": dest.provider, "bucket": dest.bucket, "object_lock": dest.object_lock_enabled},
    )
    return _serialize(dest)


@router.put("/{dest_id}", response_model=StorageDestinationResponse)
async def update_destination(
    request: Request,
    dest_id: int,
    payload: StorageDestinationUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_scope(request, "profiles:write")
    dest = (
        db.query(StorageDestination)
        .filter(StorageDestination.id == dest_id, StorageDestination.user_id == current_user.id)
        .first()
    )
    if not dest:
        raise HTTPException(status_code=404, detail="Storage destination not found")

    data = payload.model_dump(exclude_unset=True)
    if "endpoint" in data and data["endpoint"]:
        data["endpoint"] = data["endpoint"].strip().replace("https://", "").replace("http://", "").rstrip("/")
    if "access_key" in data:
        raw_ak = data.pop("access_key")
        if raw_ak and raw_ak.strip():
            data["access_key_encrypted"] = encrypt_password(raw_ak.strip())
    if "secret_key" in data:
        raw_sk = data.pop("secret_key")
        if raw_sk and raw_sk.strip():
            data["secret_key_encrypted"] = encrypt_password(raw_sk.strip())

    for key, value in data.items():
        setattr(dest, key, value)
    if not dest.object_lock_enabled:
        dest.object_lock_mode = None
        dest.object_lock_days = 0
    db.commit()
    db.refresh(dest)
    log_audit(
        db,
        action="destination.update",
        resource_type="settings",
        resource_id=dest.id,
        user=current_user,
        summary=f"Updated storage destination '{dest.name}'",
    )
    return _serialize(dest)


@router.delete("/{dest_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_destination(
    request: Request,
    dest_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_scope(request, "profiles:write")
    dest = (
        db.query(StorageDestination)
        .filter(StorageDestination.id == dest_id, StorageDestination.user_id == current_user.id)
        .first()
    )
    if not dest:
        raise HTTPException(status_code=404, detail="Storage destination not found")
    name = dest.name
    db.delete(dest)
    db.commit()
    log_audit(
        db,
        action="destination.delete",
        resource_type="settings",
        resource_id=dest_id,
        user=current_user,
        summary=f"Deleted storage destination '{name}'",
    )
    return None


@router.post("/{dest_id}/test")
async def test_saved_destination(
    request: Request,
    dest_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_scope(request, "profiles:read")
    dest = (
        db.query(StorageDestination)
        .filter(StorageDestination.id == dest_id, StorageDestination.user_id == current_user.id)
        .first()
    )
    if not dest:
        raise HTTPException(status_code=404, detail="Storage destination not found")
    try:
        svc = StorageService.from_destination(dest)
        exists = svc.client.bucket_exists(svc.bucket)
        if not exists:
            return {"success": False, "message": f"Bucket '{svc.bucket}' does not exist or cannot be created."}
        lock_msg = ""
        if dest.object_lock_enabled:
            try:
                cfg = svc.client.get_object_lock_config(svc.bucket)
                lock_msg = " · Object Lock active" if cfg is not None else " · Warning: bucket Object Lock not enabled"
            except Exception:
                lock_msg = " · Could not verify Object Lock on bucket"
        return {"success": True, "message": f"Connected to {dest.provider} bucket '{svc.bucket}'{lock_msg}"}
    except Exception as exc:
        return {"success": False, "message": f"Connection failed: {exc}"}
