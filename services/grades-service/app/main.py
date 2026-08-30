"""
Grades Service - Campus Platform
Handles student grade management with RBAC enforcement and audit logging.
Auth is delegated to auth-service via an internal token-validation call.
"""

import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Column, DateTime, Float, Integer, String, func
from sqlalchemy.orm import Session

from app.auth_client import AuthServiceUnavailable, validate_token
from app.database import Base, get_db_session, get_engine

# Configure structured logging
logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO")),
    format='{"timestamp":"%(asctime)s","level":"%(levelname)s","service":"grades-service","message":"%(message)s"}',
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
    title="Campus Grades Service",
    description="Student grade management with RBAC",
    version="2.0.0",
    docs_url="/docs" if os.getenv("ENVIRONMENT") == "dev" else None,
    redoc_url=None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


class Grade(Base):
    __tablename__ = "grades"

    id = Column(Integer, primary_key=True, autoincrement=True)
    student_id = Column(String(50), nullable=False, index=True)
    course_id = Column(String(50), nullable=False, index=True)
    semester = Column(String(20), nullable=False)
    grade_value = Column(Float, nullable=False)
    letter_grade = Column(String(2), nullable=False)
    credits = Column(Integer, nullable=False, default=3)
    professor_id = Column(String(50), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# --- Pydantic models ---
VALID_LETTER_GRADES = {
    "A",
    "A-",
    "B+",
    "B",
    "B-",
    "C+",
    "C",
    "C-",
    "D+",
    "D",
    "D-",
    "F",
}


class GradeCreate(BaseModel):
    student_id: str
    course_id: str
    semester: str
    grade_value: float = Field(ge=0.0, le=4.0)
    letter_grade: str
    credits: int = Field(default=3, ge=1, le=6)

    @field_validator("letter_grade")
    @classmethod
    def letter_grade_valid(cls, v: str) -> str:
        if v not in VALID_LETTER_GRADES:
            raise ValueError(
                f"letter_grade must be one of {sorted(VALID_LETTER_GRADES)}"
            )
        return v


class GradeResponse(BaseModel):
    id: int
    student_id: str
    course_id: str
    semester: str
    grade_value: float
    letter_grade: str
    credits: int
    professor_id: str
    created_at: datetime

    model_config = {"from_attributes": True}


class GPAResponse(BaseModel):
    student_id: str
    gpa: float
    total_credits: int
    course_count: int


# --- Auth dependency ---
async def get_current_user(request: Request):
    """Validate the bearer token against auth-service and return user context."""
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


def log_audit_event(action: str, user_id: str, resource: str, details: str):
    """Emit a structured audit log line, scraped by the ELK/CloudWatch pipeline
    and forwarded to audit-service for durable storage."""
    audit_entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "user_id": user_id,
        "resource": resource,
        "details": details,
        "service": "grades-service",
    }
    logger.info(f"AUDIT: {json.dumps(audit_entry)}")


GRADE_POINTS = {
    "A": 4.0,
    "A-": 3.7,
    "B+": 3.3,
    "B": 3.0,
    "B-": 2.7,
    "C+": 2.3,
    "C": 2.0,
    "C-": 1.7,
    "D+": 1.3,
    "D": 1.0,
    "D-": 0.7,
    "F": 0.0,
}


# Health check endpoints
@app.get("/health")
async def health():
    return {"status": "healthy", "service": "grades-service"}


@app.get("/ready")
async def ready(db: Session = Depends(get_db_session)):
    try:
        db.execute(func.now())
        return {"status": "ready", "database": "connected"}
    except Exception:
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

    grades = query.order_by(Grade.created_at.desc()).all()
    log_audit_event(
        "READ",
        user["user_id"],
        f"grades/{student_id}",
        f"Retrieved {len(grades)} grades",
    )
    return grades


@app.get("/api/v1/grades/{student_id}/gpa", response_model=GPAResponse)
async def get_student_gpa(
    student_id: str,
    user=Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    """Calculate a student's cumulative credit-weighted GPA."""
    if user["role"] == "student" and user["user_id"] != student_id:
        raise HTTPException(status_code=403, detail="Access denied")

    grades = db.query(Grade).filter(Grade.student_id == student_id).all()
    if not grades:
        return GPAResponse(
            student_id=student_id, gpa=0.0, total_credits=0, course_count=0
        )

    total_points = sum(
        GRADE_POINTS.get(g.letter_grade, g.grade_value) * g.credits for g in grades
    )
    total_credits = sum(g.credits for g in grades)
    gpa = round(total_points / total_credits, 2) if total_credits else 0.0

    return GPAResponse(
        student_id=student_id,
        gpa=gpa,
        total_credits=total_credits,
        course_count=len(grades),
    )


@app.post("/api/v1/grades", response_model=GradeResponse, status_code=201)
async def create_grade(
    grade_data: GradeCreate,
    user=Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    """Create a new grade entry. Only professors and admins can create grades."""
    if user["role"] not in ("professor", "admin"):
        log_audit_event(
            "UNAUTHORIZED_WRITE_ATTEMPT",
            user["user_id"],
            "grades",
            f"Role {user['role']} tried to create grade",
        )
        raise HTTPException(
            status_code=403, detail="Only professors and admins can assign grades"
        )

    new_grade = Grade(
        student_id=grade_data.student_id,
        course_id=grade_data.course_id,
        semester=grade_data.semester,
        grade_value=grade_data.grade_value,
        letter_grade=grade_data.letter_grade,
        credits=grade_data.credits,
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
    """Update an existing grade. Only the original professor or an admin can update."""
    grade = db.query(Grade).filter(Grade.id == grade_id).first()
    if not grade:
        raise HTTPException(status_code=404, detail="Grade not found")

    if user["role"] == "student":
        raise HTTPException(status_code=403, detail="Students cannot modify grades")

    if user["role"] == "professor" and grade.professor_id != user["user_id"]:
        log_audit_event(
            "UNAUTHORIZED_UPDATE_ATTEMPT",
            user["user_id"],
            f"grades/{grade_id}",
            "Professor tried to update another professor's grade",
        )
        raise HTTPException(
            status_code=403, detail="Can only update your own grade entries"
        )

    grade.grade_value = grade_data.grade_value
    grade.letter_grade = grade_data.letter_grade
    grade.credits = grade_data.credits
    db.commit()
    db.refresh(grade)

    log_audit_event(
        "UPDATE",
        user["user_id"],
        f"grades/{grade_id}",
        f"Grade updated for student {grade.student_id}",
    )

    return grade


@app.delete("/api/v1/grades/{grade_id}", status_code=204)
async def delete_grade(
    grade_id: int,
    user=Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    """Delete a grade entry. Admin only - this is a destructive, auditable action."""
    if user["role"] != "admin":
        log_audit_event(
            "UNAUTHORIZED_DELETE_ATTEMPT",
            user["user_id"],
            f"grades/{grade_id}",
            f"Role {user['role']} tried to delete a grade",
        )
        raise HTTPException(
            status_code=403, detail="Only admins can delete grade entries"
        )

    grade = db.query(Grade).filter(Grade.id == grade_id).first()
    if not grade:
        raise HTTPException(status_code=404, detail="Grade not found")

    db.delete(grade)
    db.commit()

    log_audit_event(
        "DELETE",
        user["user_id"],
        f"grades/{grade_id}",
        f"Grade deleted for student {grade.student_id}",
    )
    return None
