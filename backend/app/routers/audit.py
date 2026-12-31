import csv
import io
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.auth import enforce_scope, get_current_user
from app.database import get_db
from app.models import AuditLog, User
from app.schemas import AuditLogResponse, PaginatedResponse

router = APIRouter(prefix="/api/audit", tags=["Audit Log"])


def _safe_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula injection for exported CSV cells."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _build_audit_query(
    db: Session,
    user_id: int,
    action: Optional[str],
    resource_type: Optional[str],
    search: Optional[str],
):
    query = db.query(AuditLog).filter(AuditLog.user_id == user_id)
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
    return query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())


@router.get("", response_model=PaginatedResponse[AuditLogResponse])
async def list_audit_logs(
    request: Request,
    action: Optional[str] = None,
    resource_type: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List paginated audit events scoped to the authenticated user."""
    enforce_scope(request, "audit:read")
    query = _build_audit_query(db, current_user.id, action, resource_type, search)
    total = query.count()
    entries = query.limit(limit).offset(offset).all()
    return PaginatedResponse(
        items=[AuditLogResponse.model_validate(e) for e in entries],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/export")
async def export_audit_logs(
    request: Request,
    format: str = Query(default="csv", pattern="^(csv|json)$"),
    action: Optional[str] = None,
    resource_type: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = Query(default=1000, ge=1, le=10000),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Export filtered audit events as CSV or JSON."""
    enforce_scope(request, "audit:read")
    entries = _build_audit_query(db, current_user.id, action, resource_type, search).limit(limit).all()

    if format == "json":
        payload = [
            AuditLogResponse.model_validate(e).model_dump(mode="json")
            for e in entries
        ]
        return Response(
            content=json.dumps(payload, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="safedump-audit-log.json"'},
        )

    if format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "created_at", "action", "resource_type", "resource_id", "username", "summary", "details"])
        for e in entries:
            writer.writerow(
                [
                    e.id,
                    e.created_at.isoformat() if e.created_at else "",
                    _safe_csv_cell(e.action),
                    _safe_csv_cell(e.resource_type),
                    "" if e.resource_id is None else e.resource_id,
                    _safe_csv_cell(e.username),
                    _safe_csv_cell(e.summary),
                    _safe_csv_cell(e.details or ""),
                ]
            )
        return Response(
            content=buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="safedump-audit-log.csv"'},
        )

    raise HTTPException(status_code=400, detail="Unsupported export format")
