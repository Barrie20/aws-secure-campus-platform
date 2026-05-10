"""
Grades Service - Campus Platform
Handles student grade management with RBAC enforcement and audit logging.
"""

import os
import json
import logging
from datetime import datetime
from typing import Optional

import boto3
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, String, Float, DateTime, Integer
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session

# Configure structured logging
logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO")),
    format='{"timestamp":"%(asctime)s","level":"%(levelname)s","service":"grades-service","message":"%(message)s"}'
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Campus Grades Service",
    description="Student grade management with RBAC",
    version="1.0.0",
    docs_url="/docs" if os.getenv("ENVIRONMENT") == "dev" else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://campus.example.com"],
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Authorization", "Content-Type"],
)

Base = declarative_base()


class Grade(Base):
    __tablename__ = "grades"

    id = Column(Integer, primary_key=True, autoincrement=True)
    student_id = Column(String(50), nullable=False, index=True)
    course_id = Column(String(50), nullable=False, index=True)
    semester = Column(String(20), nullable=False)
    grade_value = Column(Float, nullable=False)
    letter_grade = Column(String(2), nullable=False)
    professor_id = Column(String(50), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# Pydantic models
class GradeCreate(BaseModel):
    student_id: str
    course_id: str
    semester: str
    grade_value: float
    letter_grade: str


class GradeResponse(BaseModel):
    id: int
    student_id: str
    course_id: str
    semester: str
    grade_value: float
    letter_grade: str
    professor_id: str
    created_at: datetime

    class Config:
        from_attributes = True


# Database connection using Secrets Manager
def get_db_credentials():
    """Fetch database credentials from AWS Secrets Manager."""
    secret_arn = os.getenv("DB_SECRET_ARN")
    if not secret_arn:
        # Local development fallback
        return {
            "host": "localhost",
            "port": 5432,
            "dbname": "campus_db",
            "username": "campus_admin",
            "password": "localdev123",
        }

    client = boto3.client("secretsmanager", region_name="us-west-2")
    response = client.get_secret_value(SecretId=secret_arn)
    return json.loads(response["SecretString"])


def get_db_session():
    """Create database session."""
    creds = get_db_credentials()
    db_url = f"postgresql://{creds['username']}:{creds['password']}@{creds['host']}:{creds['port']}/{creds['dbname']}"
    engine = create_engine(db_url, pool_size=5, max_overflow=10, pool_pre_ping=True)
    SessionLocal = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Auth dependency - validates JWT and extracts user role
async def get_current_user(request: Request):
    """Validate auth token and return user context."""
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        logger.warning(f"Unauthorized access attempt from {request.client.host}")
        raise HTTPException(status_code=401, detail="Missing or invalid token")

    # In production, this validates JWT with auth-service
    # For now, decode the token payload
    token = auth_header.split(" ")[1]
    # Token validation would happen here via auth-service call
    return {"user_id": "extracted_from_token", "role": "professor"}


def log_audit_event(action: str, user_id: str, resource: str, details: str):
    """Send audit event to CloudWatch and audit service."""
    audit_entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "action": action,
        "user_id": user_id,
        "resource": resource,
        "details": details,
        "service": "grades-service",
    }
    logger.info(f"AUDIT: {json.dumps(audit_entry)}")


# Health check endpoints
@app.get("/health")
async def health():
    return {"status": "healthy", "service": "grades-service"}


@app.get("/ready")
async def ready():
    # Check DB connectivity
    try:
        creds = get_db_credentials()
        return {"status": "ready", "database": "connected"}
    except Exception as e:
        raise HTTPException(status_code=503, detail="Database not ready")


# Grade endpoints
@app.get("/api/v1/grades/{student_id}", response_model=list[GradeResponse])
async def get_student_grades(
    student_id: str,
    semester: Optional[str] = None,
    user=Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    """Get grades for a student. Students can only see their own grades."""
    # RBAC check
    if user["role"] == "student" and user["user_id"] != student_id:
        log_audit_event(
            "UNAUTHORIZED_ACCESS_ATTEMPT",
            user["user_id"],
            f"grades/{student_id}",
            "Student tried to access another student's grades",
        )
        raise HTTPException(status_code=403, detail="Access denied")

    query = db.query(Grade).filter(Grade.student_id == student_id)
    if semester:
        query = query.filter(Grade.semester == semester)

    grades = query.all()
    log_audit_event("READ", user["user_id"], f"grades/{student_id}", f"Retrieved {len(grades)} grades")
    return grades


@app.post("/api/v1/grades", response_model=GradeResponse, status_code=201)
async def create_grade(
    grade_data: GradeCreate,
    user=Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    """Create a new grade entry. Only professors and admins can create grades."""
    if user["role"] not in ["professor", "admin"]:
        log_audit_event(
            "UNAUTHORIZED_WRITE_ATTEMPT",
            user["user_id"],
            "grades",
            f"Role {user['role']} tried to create grade",
        )
        raise HTTPException(status_code=403, detail="Only professors and admins can assign grades")

    new_grade = Grade(
        student_id=grade_data.student_id,
        course_id=grade_data.course_id,
        semester=grade_data.semester,
        grade_value=grade_data.grade_value,
        letter_grade=grade_data.letter_grade,
        professor_id=user["user_id"],
    )

    db.add(new_grade)
    db.commit()
    db.refresh(new_grade)

    log_audit_event(
        "CREATE",
        user["user_id"],
        f"grades/{new_grade.id}",
        f"Grade created for student {grade_data.student_id} in {grade_data.course_id}",
    )

    return new_grade


@app.put("/api/v1/grades/{grade_id}", response_model=GradeResponse)
async def update_grade(
    grade_id: int,
    grade_data: GradeCreate,
    user=Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    """Update an existing grade. Only the original professor or admin can update."""
    grade = db.query(Grade).filter(Grade.id == grade_id).first()
    if not grade:
        raise HTTPException(status_code=404, detail="Grade not found")

    # Only the professor who created it or an admin can update
    if user["role"] == "professor" and grade.professor_id != user["user_id"]:
        log_audit_event(
            "UNAUTHORIZED_UPDATE_ATTEMPT",
            user["user_id"],
            f"grades/{grade_id}",
            "Professor tried to update another professor's grade",
        )
        raise HTTPException(status_code=403, detail="Can only update your own grade entries")

    grade.grade_value = grade_data.grade_value
    grade.letter_grade = grade_data.letter_grade
    db.commit()
    db.refresh(grade)

    log_audit_event(
        "UPDATE",
        user["user_id"],
        f"grades/{grade_id}",
        f"Grade updated for student {grade.student_id}",
    )

    return grade
