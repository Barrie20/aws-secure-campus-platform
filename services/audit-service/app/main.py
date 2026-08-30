"""
Audit Service - Campus Platform
Central, tamper-evident audit trail for every sensitive action taken across
the platform (grade changes, payments, access-control decisions). Other
services POST structured audit events here; this service persists them to
Postgres for fast queries and to S3 (versioned + KMS-encrypted) for
long-term, compliance-grade retention. Read access is restricted to
admins/SRE via auth-service RBAC.
"""

import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

import boto3
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import JSON, Column, DateTime, Integer, String, func
from sqlalchemy.orm import Session

from app.auth_client import AuthServiceUnavailable, validate_token
from app.database import Base, get_db_session, get_engine

logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO")),
    format='{"timestamp":"%(asctime)s","level":"%(levelname)s","service":"audit-service","message":"%(message)s"}',
)
logger = logging.getLogger(__name__)

ALLOWED_ORIGINS = [
    o.strip()
    for o in os.getenv("ALLOWED_ORIGINS", "https://campus.example.com").split(",")
    if o.strip()
]

# Internal-only endpoint: other campus services call this to submit audit
# events. Protected by a shared-secret header rather than end-user JWTs,
# since the caller is a service account, not a human.
INTERNAL_SERVICE_TOKEN = os.getenv("INTERNAL_SERVICE_TOKEN", "")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if os.getenv("ENVIRONMENT", "dev") == "dev":
        Base.metadata.create_all(bind=get_engine())
    yield


app = FastAPI(
    title="Campus Audit Service",
    version="1.0.0",
    docs_url="/docs" if os.getenv("ENVIRONMENT") == "dev" else None,
    redoc_url=None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "X-Internal-Token"],
)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(100), nullable=True)
    action = Column(String(50), nullable=False, index=True)
    resource_type = Column(String(50), nullable=False, index=True)
    resource_id = Column(String(100), nullable=True)
    details = Column(JSON, nullable=True)
    source_service = Column(String(50), nullable=False, index=True)
    ip_address = Column(String(45), nullable=True)
    timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class AuditEventCreate(BaseModel):
    user_id: Optional[str] = None
    action: str
    resource_type: str
    resource_id: Optional[str] = None
    details: Optional[dict] = None
    source_service: str
    ip_address: Optional[str] = None


class AuditEventResponse(BaseModel):
    id: int
    user_id: Optional[str]
    action: str
    resource_type: str
    resource_id: Optional[str]
    details: Optional[dict]
    source_service: str
    timestamp: datetime

    model_config = {"from_attributes": True}


def archive_to_s3(event: AuditLog):
    """Write an append-only copy of the event to the audit S3 bucket.

    Best-effort: S3 unavailability must never block ingestion, since
    Postgres remains the source of truth for queries and this is a
    secondary, long-term compliance copy.
    """
    bucket = os.getenv("AUDIT_BUCKET_NAME")
    if not bucket:
        return
    try:
        client = boto3.client("s3", region_name=os.getenv("AWS_REGION", "us-west-2"))
        key = f"{event.source_service}/{event.timestamp:%Y/%m/%d}/{event.id}-{event.action}.json"
        client.put_object(
            Bucket=bucket,
            Key=key,
            Body=json.dumps(
                {
                    "id": event.id,
                    "user_id": event.user_id,
                    "action": event.action,
                    "resource_type": event.resource_type,
                    "resource_id": event.resource_id,
                    "details": event.details,
                    "source_service": event.source_service,
                    "ip_address": event.ip_address,
                    "timestamp": event.timestamp.isoformat(),
                }
            ).encode("utf-8"),
            ContentType="application/json",
        )
    except Exception as exc:  # noqa: BLE001
        logger.error(f"Failed to archive audit event {event.id} to S3: {exc}")


async def get_current_user(request: Request):
    """Validate the bearer token for human (admin/SRE) callers reading audit data."""
    auth_header = request.headers.get("Authorization")
    try:
        result = validate_token(auth_header)
    except AuthServiceUnavailable:
        raise HTTPException(
            status_code=503, detail="Authentication service unavailable"
        )

    if not result.get("valid"):
        raise HTTPException(
            status_code=result.get("status_code", 401),
            detail=result.get("detail", "Unauthorized"),
        )

    return {"user_id": result["user_id"], "role": result["role"]}


def require_admin(user: dict):
    if user["role"] not in ("admin",):
        raise HTTPException(
            status_code=403, detail="Audit log access is restricted to admins"
        )


@app.get("/health")
async def health():
    return {"status": "healthy", "service": "audit-service"}


@app.get("/ready")
async def ready(db: Session = Depends(get_db_session)):
    try:
        db.execute(func.now())
        return {"status": "ready", "database": "connected"}
    except Exception:
        raise HTTPException(status_code=503, detail="Database not ready")


@app.post("/api/v1/audit/events", response_model=AuditEventResponse, status_code=201)
async def ingest_event(
    event: AuditEventCreate,
    request: Request,
    db: Session = Depends(get_db_session),
):
    """
    Internal service-to-service endpoint: grades/payments/auth services
    call this to record a durable audit event. Authenticated with a shared
    internal token instead of an end-user JWT.
    """
    provided_token = request.headers.get("X-Internal-Token", "")
    if not INTERNAL_SERVICE_TOKEN or provided_token != INTERNAL_SERVICE_TOKEN:
        logger.warning(
            f"Rejected audit event ingestion with invalid internal token from {request.client.host if request.client else 'unknown'}"
        )
        raise HTTPException(status_code=401, detail="Invalid internal service token")

    entry = AuditLog(
        user_id=event.user_id,
        action=event.action,
        resource_type=event.resource_type,
        resource_id=event.resource_id,
        details=event.details,
        source_service=event.source_service,
        ip_address=event.ip_address,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)

    archive_to_s3(entry)

    return entry


@app.get("/api/v1/audit/events", response_model=list[AuditEventResponse])
async def list_events(
    user=Depends(get_current_user),
    db: Session = Depends(get_db_session),
    action: Optional[str] = None,
    resource_type: Optional[str] = None,
    source_service: Optional[str] = None,
    limit: int = Query(default=100, le=1000),
):
    """Query the audit trail. Admin only."""
    require_admin(user)

    query = db.query(AuditLog)
    if action:
        query = query.filter(AuditLog.action == action)
    if resource_type:
        query = query.filter(AuditLog.resource_type == resource_type)
    if source_service:
        query = query.filter(AuditLog.source_service == source_service)

    return query.order_by(AuditLog.timestamp.desc()).limit(limit).all()


@app.get("/api/v1/audit/summary")
async def get_summary(
    user=Depends(get_current_user),
    db: Session = Depends(get_db_session),
    hours: int = Query(default=24, ge=1, le=720),
):
    """Aggregate counts of unauthorized/suspicious actions in the last N hours. Admin only."""
    require_admin(user)

    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=hours)

    rows = (
        db.query(AuditLog.action, func.count(AuditLog.id))
        .filter(AuditLog.timestamp >= since, AuditLog.action.like("UNAUTHORIZED%"))
        .group_by(AuditLog.action)
        .all()
    )

    total_events = (
        db.query(func.count(AuditLog.id)).filter(AuditLog.timestamp >= since).scalar()
        or 0
    )

    return {
        "window_hours": hours,
        "total_events": total_events,
        "unauthorized_by_type": {action: count for action, count in rows},
    }
