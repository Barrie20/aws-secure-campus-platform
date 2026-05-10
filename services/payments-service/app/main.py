"""
Payments Service - Campus Platform
Handles fee management, payment tracking, and financial audit trail.
"""

import os
import json
import logging
from datetime import datetime
from decimal import Decimal
from typing import Optional
from enum import Enum

import boto3
from fastapi import FastAPI, Depends, HTTPException, Request
from pydantic import BaseModel

logging.basicConfig(
    level=logging.INFO,
    format='{"timestamp":"%(asctime)s","level":"%(levelname)s","service":"payments-service","message":"%(message)s"}'
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Campus Payments Service", version="1.0.0")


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


class PaymentCreate(BaseModel):
    student_id: str
    fee_type: FeeType
    amount: float
    semester: str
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


class StudentBalance(BaseModel):
    student_id: str
    total_due: float
    total_paid: float
    outstanding: float
    fees_breakdown: list[dict]


def send_payment_notification(student_id: str, amount: float, status: str):
    """Send payment notification via SNS."""
    sns_topic = os.getenv("PAYMENT_SNS_TOPIC")
    if not sns_topic:
        logger.info(f"[LOCAL] Payment notification: {student_id} - ${amount} - {status}")
        return

    client = boto3.client("sns", region_name="us-west-2")
    client.publish(
        TopicArn=sns_topic,
        Message=json.dumps({
            "student_id": student_id,
            "amount": amount,
            "status": status,
            "timestamp": datetime.utcnow().isoformat(),
        }),
        Subject=f"Payment {status} - ${amount}",
    )


@app.get("/health")
async def health():
    return {"status": "healthy", "service": "payments-service"}


@app.get("/ready")
async def ready():
    return {"status": "ready"}


@app.get("/api/v1/payments/balance/{student_id}", response_model=StudentBalance)
async def get_student_balance(student_id: str, request: Request):
    """
    Get student's current financial balance.
    Students can only view their own balance.
    Finance staff and admins can view any student.
    """
    # RBAC check would happen here via auth-service
    logger.info(f"Balance inquiry for student {student_id}")

    # In production, this queries the payments table
    return StudentBalance(
        student_id=student_id,
        total_due=15000.00,
        total_paid=10000.00,
        outstanding=5000.00,
        fees_breakdown=[
            {"type": "tuition", "amount": 12000.00, "paid": 8000.00},
            {"type": "technology", "amount": 1500.00, "paid": 1000.00},
            {"type": "health", "amount": 1000.00, "paid": 1000.00},
            {"type": "parking", "amount": 500.00, "paid": 0.00},
        ],
    )


@app.post("/api/v1/payments", response_model=PaymentResponse, status_code=201)
async def process_payment(payment: PaymentCreate, request: Request):
    """
    Process a fee payment.
    Creates audit trail and sends notification.
    """
    logger.info(f"Processing payment: {payment.student_id} - ${payment.amount} - {payment.fee_type}")

    # Generate transaction ID
    import uuid
    transaction_id = f"TXN-{uuid.uuid4().hex[:12].upper()}"

    # In production:
    # 1. Validate student exists
    # 2. Validate fee amount matches expected
    # 3. Process payment
    # 4. Update balance
    # 5. Create audit record
    # 6. Send notification

    send_payment_notification(payment.student_id, payment.amount, "completed")

    return PaymentResponse(
        id=1,
        student_id=payment.student_id,
        fee_type=payment.fee_type.value,
        amount=payment.amount,
        status=PaymentStatus.COMPLETED.value,
        semester=payment.semester,
        transaction_id=transaction_id,
        created_at=datetime.utcnow(),
    )


@app.get("/api/v1/payments/history/{student_id}")
async def get_payment_history(
    student_id: str,
    semester: Optional[str] = None,
    status: Optional[PaymentStatus] = None,
):
    """Get payment history for a student with optional filters."""
    logger.info(f"Payment history request for {student_id}")
    return {"payments": [], "total": 0}


@app.get("/api/v1/payments/overdue")
async def get_overdue_payments():
    """
    Get all overdue payments. Finance staff only.
    Used for generating reminder notifications and reports.
    """
    return {"overdue_accounts": [], "total_outstanding": 0.0}
