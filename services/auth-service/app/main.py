"""
Auth Service - Campus Platform
Handles authentication, JWT token management, RBAC token validation, and
brute-force detection with account lockout.
"""

import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import Base, get_db, get_engine
from app.models import LoginAttempt, User
from app.security import (
    blocklist_token,
    create_access_token,
    decode_access_token,
    is_token_blocked,
    verify_password,
)

logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO")),
    format='{"timestamp":"%(asctime)s","level":"%(levelname)s","service":"auth-service","message":"%(message)s"}',
)
logger = logging.getLogger(__name__)

ALLOWED_ORIGINS = [
    o.strip()
    for o in os.getenv("ALLOWED_ORIGINS", "https://campus.example.com").split(",")
    if o.strip()
]

MAX_LOGIN_ATTEMPTS = int(os.getenv("MAX_LOGIN_ATTEMPTS", "5"))
LOCKOUT_DURATION = int(os.getenv("LOCKOUT_DURATION_MINUTES", "15"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure tables exist on startup. In prod, migrations should own this instead."""
    if os.getenv("ENVIRONMENT", "dev") == "dev":
        Base.metadata.create_all(bind=get_engine())
    yield


app = FastAPI(
    title="Campus Auth Service",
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


# --- Request/Response models ---
class LoginRequest(BaseModel):
    email: EmailStr
    password: str

    @field_validator("password")
    @classmethod
    def password_not_empty(cls, v: str) -> str:
        if not v:
            raise ValueError("password must not be empty")
        return v


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user_role: str


class TokenValidateResponse(BaseModel):
    valid: bool
    user_id: str
    role: str
    email: str


def log_security_event(event_type: str, details: dict):
    """Log security events in a structured way for SIEM/CloudWatch ingestion."""
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event_type": event_type,
        "service": "auth-service",
        **details,
    }
    logger.warning(f"SECURITY_EVENT: {json.dumps(event)}")


def record_login_attempt(
    db: Session,
    email: str,
    ip: str,
    user_agent: str,
    success: bool,
    reason: Optional[str] = None,
):
    db.add(
        LoginAttempt(
            email=email,
            ip_address=ip,
            user_agent=user_agent,
            success=success,
            failure_reason=reason,
        )
    )
    db.commit()


@app.get("/health")
async def health():
    return {"status": "healthy", "service": "auth-service"}


@app.get("/ready")
async def ready(db: Session = Depends(get_db)):
    try:
        db.execute(func.now())
        return {"status": "ready", "database": "connected"}
    except Exception:
        raise HTTPException(status_code=503, detail="Database not ready")


@app.post("/api/v1/auth/login", response_model=LoginResponse)
async def login(
    request: Request, login_data: LoginRequest, db: Session = Depends(get_db)
):
    """
    Authenticate user and return a JWT token.
    Implements brute-force protection with account lockout after
    MAX_LOGIN_ATTEMPTS consecutive failures.
    """
    client_ip = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("User-Agent", "unknown")

    user = db.query(User).filter(User.email == login_data.email).first()

    # Lockout check - do this before revealing whether the account exists
    if (
        user
        and user.locked_until
        and user.locked_until > datetime.now(timezone.utc).replace(tzinfo=None)
    ):
        log_security_event(
            "LOGIN_BLOCKED_LOCKED_ACCOUNT",
            {"email": login_data.email, "ip_address": client_ip},
        )
        record_login_attempt(
            db, login_data.email, client_ip, user_agent, False, "account_locked"
        )
        raise HTTPException(
            status_code=423,
            detail="Account temporarily locked due to repeated failed logins",
        )

    if (
        not user
        or not user.is_active
        or not verify_password(login_data.password, user.password_hash)
    ):
        if user:
            user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
            if user.failed_login_attempts >= MAX_LOGIN_ATTEMPTS:
                user.locked_until = datetime.now(timezone.utc).replace(
                    tzinfo=None
                ) + timedelta(minutes=LOCKOUT_DURATION)
                log_security_event(
                    "ACCOUNT_LOCKED",
                    {
                        "email": login_data.email,
                        "ip_address": client_ip,
                        "attempts": user.failed_login_attempts,
                    },
                )
            db.commit()

        log_security_event(
            "LOGIN_FAILED",
            {
                "email": login_data.email,
                "ip_address": client_ip,
                "user_agent": user_agent,
            },
        )
        record_login_attempt(
            db, login_data.email, client_ip, user_agent, False, "invalid_credentials"
        )
        raise HTTPException(status_code=401, detail="Invalid email or password")

    # Successful login
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()

    record_login_attempt(db, login_data.email, client_ip, user_agent, True, None)
    logger.info(f"Successful login for {login_data.email} from {client_ip}")

    token, expires_in = create_access_token(
        user_id=str(user.id), email=user.email, role=user.role
    )
    return LoginResponse(access_token=token, expires_in=expires_in, user_role=user.role)


@app.post("/api/v1/auth/validate", response_model=TokenValidateResponse)
async def validate_token(request: Request):
    """Validate a JWT token - called by other services for auth checks."""
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="No token provided")

    token = auth_header.split(" ", 1)[1]

    if is_token_blocked(token):
        raise HTTPException(status_code=401, detail="Token has been revoked")

    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    return TokenValidateResponse(
        valid=True,
        user_id=payload["sub"],
        role=payload["role"],
        email=payload["email"],
    )


@app.post("/api/v1/auth/logout")
async def logout(request: Request):
    """Invalidate token by adding it to the Redis blocklist for its remaining TTL."""
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="No token provided")

    token = auth_header.split(" ", 1)[1]
    payload = decode_access_token(token)
    if payload:
        remaining = payload["exp"] - int(datetime.now(timezone.utc).timestamp())
        if remaining > 0:
            blocklist_token(token, remaining)

    logger.info("Token invalidated")
    return {"message": "Logged out successfully"}


@app.get("/api/v1/auth/suspicious-activity")
async def get_suspicious_activity(db: Session = Depends(get_db)):
    """
    Returns recent suspicious login activity for the audit dashboard:
    - IPs with 3+ failed attempts in the last hour
    - Currently locked accounts
    """
    one_hour_ago = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)

    failed_by_ip = (
        db.query(LoginAttempt.ip_address, func.count(LoginAttempt.id).label("attempts"))
        .filter(LoginAttempt.success.is_(False), LoginAttempt.timestamp >= one_hour_ago)
        .group_by(LoginAttempt.ip_address)
        .having(func.count(LoginAttempt.id) >= 3)
        .all()
    )

    locked_accounts = (
        db.query(func.count(User.id))
        .filter(
            User.locked_until.isnot(None),
            User.locked_until > datetime.now(timezone.utc).replace(tzinfo=None),
        )
        .scalar()
    )

    return {
        "suspicious_events": [
            {"ip_address": ip, "failed_attempts": count} for ip, count in failed_by_ip
        ],
        "total_blocked_ips": len(failed_by_ip),
        "accounts_locked": locked_accounts or 0,
    }
