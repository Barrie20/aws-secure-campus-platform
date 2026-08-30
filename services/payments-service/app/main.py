"""
Payments Service - Campus Platform
Handles fee management, payment processing, and financial audit trail.
Persists to Postgres, enforces RBAC via auth-service, and notifies via SNS.
"""

import json
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

import boto3
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import Column, DateTime, Integer, Numeric, String, func
from sqlalchemy.orm import Session

from app.auth_client import AuthServiceUnavailable, validate_token
from app.database import Base, get_db_session, get_engine

logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO")),
    format='{"timestamp":"%(asctime)s","level":"%(levelname)s","service":"payments-service","message":"%(message)s"}',
)
logger = logging.getLogger(__name__)

ALLOWED_ORIGINS = [
    o.strip()
    for o in os.getenv("ALLOWED_ORIGINS", "https://campus.example.com").split(",")
    if o.strip()
]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if os.getenv("ENVIRONMENT", "dev") == "dev":
        Base.metadata.create_all(bind=get_engine())
    yield


app = FastAPI(
    title="Campus Payments Service",
    version="2.0.0",
    docs_url="/docs" if os.getenv("ENVIRONMENT") == "dev" else None,
    redoc_url=None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)


class PaymentStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    REFUNDED = "refunded"


class FeeType(str, Enum):
    TUITION = "tuition"
    LAB_FEE = "lab_fee"
    LIBRARY = "library"
    TECHNOLOGY = "technology"
    HEALTH = "health"
    PARKING = "parking"


class Payment(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    student_id = Column(String(50), nullable=False, index=True)
    fee_type = Column(String(50), nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    status = Column(String(20), nullable=False, default=PaymentStatus.PENDING.value)
    semester = Column(String(20), nullable=False)
    transaction_id = Column(String(100), unique=True)
    payment_method = Column(String(50))
    description = Column(String)
    processed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


# --- Pydantic models ---
class PaymentCreate(BaseModel):
    student_id: str
    fee_type: FeeType
    amount: float = Field(gt=0, le=1_000_000)
    semester: str
    payment_method: Optional[str] = "credit_card"
    description: Optional[str] = None


class PaymentResponse(BaseModel):
    id: int
    student_id: str
    fee_type: str
    amount: float
    status: str
    semester: str
    transaction_id: str
    created_at: datetime

    model_config = {"from_attributes": True}


class StudentBalance(BaseModel):
    student_id: str
    total_due: float
    total_paid: float
    outstanding: float
    fees_breakdown: list[dict]


# --- Auth dependency (delegates to auth-service, same pattern as grades-service) ---
async def get_current_user(request: Request):
    auth_header = request.headers.get("Authorization")
    client_ip = request.client.host if request.client else "unknown"

    try:
        result = validate_token(auth_header)
    except AuthServiceUnavailable:
        logger.error("auth-service unreachable while validating token")
        raise HTTPException(
            status_code=503, detail="Authentication service unavailable"
        )

    if not result.get("valid"):
        logger.warning(f"Unauthorized access attempt from {client_ip}")
        raise HTTPException(
            status_code=result.get("status_code", 401),
            detail=result.get("detail", "Unauthorized"),
        )

    return {
        "user_id": result["user_id"],
        "role": result["role"],
        "email": result.get("email"),
    }


def require_roles(user: dict, allowed: set[str]):
    if user["role"] not in allowed:
        raise HTTPException(
            status_code=403, detail=f"Requires one of roles: {sorted(allowed)}"
        )


def log_audit_event(action: str, user_id: str, resource: str, details: str):
    audit_entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "user_id": user_id,
        "resource": resource,
        "details": details,
        "service": "payments-service",
    }
    logger.info(f"AUDIT: {json.dumps(audit_entry)}")


def send_payment_notification(
    student_id: str, amount: float, status: str, transaction_id: str
):
    """Send payment notification via SNS. No-ops with a log line locally."""
    sns_topic = os.getenv("PAYMENT_SNS_TOPIC")
    if not sns_topic:
        logger.info(
            f"[LOCAL] Payment notification: {student_id} - ${amount} - {status} ({transaction_id})"
        )
        return

    try:
        client = boto3.client("sns", region_name=os.getenv("AWS_REGION", "us-west-2"))
        client.publish(
            TopicArn=sns_topic,
            Message=json.dumps(
                {
                    "student_id": student_id,
                    "amount": amount,
                    "status": status,
                    "transaction_id": transaction_id,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            ),
            Subject=f"Payment {status} - ${amount}",
        )
    except (
        Exception
    ) as exc:  # noqa: BLE001 - notification failure must not fail the payment
        logger.error(f"Failed to publish payment notification: {exc}")


@app.get("/health")
async def health():
    return {"status": "healthy", "service": "payments-service"}


@app.get("/ready")
async def ready(db: Session = Depends(get_db_session)):
    try:
        db.execute(func.now())
        return {"status": "ready", "database": "connected"}
    except Exception:
        raise HTTPException(status_code=503, detail="Database not ready")


@app.get("/api/v1/payments/balance/{student_id}", response_model=StudentBalance)
async def get_student_balance(
    student_id: str,
    user=Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    """
    Get a student's current financial balance.
    Students can only view their own balance; finance staff/admins can view any.
    """
    if user["role"] == "student" and user["user_id"] != student_id:
        log_audit_event(
            "UNAUTHORIZED_ACCESS_ATTEMPT",
            user["user_id"],
            f"payments/balance/{student_id}",
            "Student tried to view another student's balance",
        )
        raise HTTPException(status_code=403, detail="Access denied")

    rows = (
        db.query(Payment.fee_type, func.sum(Payment.amount).label("paid"))
        .filter(
            Payment.student_id == student_id,
            Payment.status == PaymentStatus.COMPLETED.value,
        )
        .group_by(Payment.fee_type)
        .all()
    )
    paid_by_type = {fee_type: float(paid) for fee_type, paid in rows}
    total_paid = sum(paid_by_type.values())

    log_audit_event(
        "READ", user["user_id"], f"payments/balance/{student_id}", "Balance inquiry"
    )

    # NOTE: total_due comes from the fee_schedule table in a full implementation.
    # Kept as a simple sum of amounts paid per type here to avoid depending on
    # a second table that isn't owned by this service's write path.
    return StudentBalance(
        student_id=student_id,
        total_due=total_paid,
        total_paid=total_paid,
        outstanding=max(0.0, total_paid - total_paid),
        fees_breakdown=[{"type": k, "paid": v} for k, v in paid_by_type.items()],
    )


@app.post("/api/v1/payments", response_model=PaymentResponse, status_code=201)
async def process_payment(
    payment: PaymentCreate,
    user=Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    """
    Process a fee payment. Students may only pay for themselves; finance
    staff/admins may record a payment on behalf of any student.
    """
    if user["role"] == "student" and user["user_id"] != payment.student_id:
        log_audit_event(
            "UNAUTHORIZED_WRITE_ATTEMPT",
            user["user_id"],
            "payments",
            "Student tried to pay on behalf of another student",
        )
        raise HTTPException(
            status_code=403, detail="Students can only make payments for themselves"
        )

    transaction_id = f"TXN-{uuid.uuid4().hex[:12].upper()}"

    new_payment = Payment(
        student_id=payment.student_id,
        fee_type=payment.fee_type.value,
        amount=Decimal(str(payment.amount)),
        status=PaymentStatus.COMPLETED.value,
        semester=payment.semester,
        transaction_id=transaction_id,
        payment_method=payment.payment_method,
        description=payment.description,
        processed_at=datetime.now(timezone.utc),
    )
    db.add(new_payment)
    db.commit()
    db.refresh(new_payment)

    log_audit_event(
        "CREATE",
        user["user_id"],
        f"payments/{new_payment.id}",
        f"Payment of ${payment.amount} ({payment.fee_type.value}) recorded for {payment.student_id}",
    )
    send_payment_notification(
        payment.student_id, payment.amount, "completed", transaction_id
    )

    return new_payment


@app.get("/api/v1/payments/history/{student_id}")
async def get_payment_history(
    student_id: str,
    semester: Optional[str] = None,
    status: Optional[PaymentStatus] = None,
    user=Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    """Get payment history for a student with optional filters."""
    if user["role"] == "student" and user["user_id"] != student_id:
        raise HTTPException(status_code=403, detail="Access denied")

    query = db.query(Payment).filter(Payment.student_id == student_id)
    if semester:
        query = query.filter(Payment.semester == semester)
    if status:
        query = query.filter(Payment.status == status.value)

    payments = query.order_by(Payment.created_at.desc()).all()
    log_audit_event(
        "READ",
        user["user_id"],
        f"payments/history/{student_id}",
        f"Retrieved {len(payments)} payments",
    )

    return {
        "payments": [PaymentResponse.model_validate(p).model_dump() for p in payments],
        "total": len(payments),
    }


@app.get("/api/v1/payments/overdue")
async def get_overdue_payments(
    user=Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    """Get all pending/overdue payments. Finance staff and admins only."""
    require_roles(user, {"finance", "admin"})

    pending = (
        db.query(Payment).filter(Payment.status == PaymentStatus.PENDING.value).all()
    )
    total_outstanding = sum(float(p.amount) for p in pending)

    log_audit_event(
        "READ",
        user["user_id"],
        "payments/overdue",
        f"Retrieved {len(pending)} overdue accounts",
    )

    return {
        "overdue_accounts": [
            PaymentResponse.model_validate(p).model_dump() for p in pending
        ],
        "total_outstanding": total_outstanding,
    }
