from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import AuditLog, User
from app.schemas import AuditLogResponse, PaginatedResponse

router = APIRouter(prefix="/api/audit", tags=["Audit Log"])


@router.get("", response_model=PaginatedResponse[AuditLogResponse])
async def list_audit_logs(
    action: Optional[str] = None,
    resource_type: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List paginated audit events scoped to the authenticated user."""
    query = db.query(AuditLog).filter(AuditLog.user_id == current_user.id)

    if action and action.strip():
        query = query.filter(AuditLog.action == action.strip())
    if resource_type and resource_type.strip():
        query = query.filter(AuditLog.resource_type == resource_type.strip())
    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                AuditLog.summary.ilike(term),
                AuditLog.action.ilike(term),
                AuditLog.username.ilike(term),
            )
        )

    total = query.count()
    entries = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).offset(offset).all()
    return PaginatedResponse(
        items=[AuditLogResponse.model_validate(e) for e in entries],
        total=total,
        limit=limit,
        offset=offset,
    )
