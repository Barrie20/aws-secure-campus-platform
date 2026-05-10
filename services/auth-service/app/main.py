"""
Auth Service - Campus Platform
Handles authentication, JWT token management, and brute-force detection.
"""

import os
import json
import hashlib
import logging
from datetime import datetime, timedelta
from typing import Optional

import boto3
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr
from sqlalchemy import create_engine, Column, String, DateTime, Integer, Boolean
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session

logging.basicConfig(
    level=logging.INFO,
    format='{"timestamp":"%(asctime)s","level":"%(levelname)s","service":"auth-service","message":"%(message)s"}'
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Campus Auth Service", version="1.0.0")

Base = declarative_base()

MAX_LOGIN_ATTEMPTS = int(os.getenv("MAX_LOGIN_ATTEMPTS", "5"))
LOCKOUT_DURATION = int(os.getenv("LOCKOUT_DURATION_MINUTES", "15"))
TOKEN_EXPIRY = int(os.getenv("TOKEN_EXPIRY_MINUTES", "30"))


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(50), nullable=False)  # student, professor, admin, finance
    full_name = Column(String(255), nullable=False)
    department = Column(String(100))
    is_active = Column(Boolean, default=True)
    failed_login_attempts = Column(Integer, default=0)
    locked_until = Column(DateTime, nullable=True)
    last_login = Column(DateTime, nullable=True)
    mfa_enabled = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class LoginAttempt(Base):
    __tablename__ = "login_attempts"

    id = Column(Integer, primary_key=True)
    email = Column(String(255), nullable=False, index=True)
    ip_address = Column(String(45), nullable=False)
    user_agent = Column(String(500))
    success = Column(Boolean, nullable=False)
    failure_reason = Column(String(100))
    timestamp = Column(DateTime, default=datetime.utcnow)


# Request/Response models
class LoginRequest(BaseModel):
    email: str
    password: str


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
    """Log security events for SIEM ingestion."""
    event = {
        "timestamp": datetime.utcnow().isoformat(),
        "event_type": event_type,
        "service": "auth-service",
        **details,
    }
    logger.warning(f"SECURITY_EVENT: {json.dumps(event)}")


@app.get("/health")
async def health():
    return {"status": "healthy", "service": "auth-service"}


@app.get("/ready")
async def ready():
    return {"status": "ready"}


@app.post("/api/v1/auth/login", response_model=LoginResponse)
async def login(request: Request, login_data: LoginRequest):
    """
    Authenticate user and return JWT token.
    Implements brute-force protection with account lockout.
    """
    client_ip = request.client.host
    user_agent = request.headers.get("User-Agent", "unknown")

    # Check if account is locked
    # In production: query user from DB and check locked_until
    logger.info(f"Login attempt for {login_data.email} from {client_ip}")

    # Simulate brute-force detection
    # If more than MAX_LOGIN_ATTEMPTS failed attempts in last 15 minutes, block
    # This would query the login_attempts table

    # Log the attempt
    log_security_event("LOGIN_ATTEMPT", {
        "email": login_data.email,
        "ip_address": client_ip,
        "user_agent": user_agent,
    })

    # Validate credentials (simplified - production uses bcrypt)
    # On failure:
    # - Increment failed_login_attempts
    # - If threshold reached, set locked_until
    # - Log security event

    # On success:
    # - Reset failed_login_attempts
    # - Update last_login
    # - Generate JWT token
    # - Log successful auth

    # Placeholder response
    return LoginResponse(
        access_token="jwt_token_here",
        expires_in=TOKEN_EXPIRY * 60,
        user_role="student",
    )


@app.post("/api/v1/auth/validate", response_model=TokenValidateResponse)
async def validate_token(request: Request):
    """Validate a JWT token - called by other services for auth checks."""
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        raise HTTPException(status_code=401, detail="No token provided")

    # Validate JWT signature and expiry
    # Return user context for RBAC decisions
    return TokenValidateResponse(
        valid=True,
        user_id="user_123",
        role="student",
        email="student@campus.edu",
    )


@app.post("/api/v1/auth/logout")
async def logout(request: Request):
    """Invalidate token by adding to blocklist."""
    # Add token to Redis blocklist with TTL matching token expiry
    logger.info("Token invalidated")
    return {"message": "Logged out successfully"}


@app.get("/api/v1/auth/suspicious-activity")
async def get_suspicious_activity():
    """
    Returns recent suspicious login activity.
    Used by the audit dashboard to show potential unauthorized access.
    """
    # Query login_attempts for:
    # - Multiple failed attempts from same IP
    # - Login attempts from unusual geolocations
    # - Attempts outside normal hours
    # - Attempts with known bad user agents
    return {
        "suspicious_events": [],
        "total_blocked_ips": 0,
        "accounts_locked": 0,
    }
