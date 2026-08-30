"""
Tests for Grades Service
Run: python -m pytest tests/ -v
"""
import os
from unittest.mock import MagicMock, patch

os.environ.setdefault("ENVIRONMENT", "dev")

import pytest
from fastapi.testclient import TestClient

with patch("boto3.client"):
    from app.main import app, get_current_user

client = TestClient(app)


def override_user(user_id: str, role: str):
    async def _override():
        return {"user_id": user_id, "role": role, "email": f"{user_id}@campus.edu"}
    return _override


class TestHealthEndpoints:
    def test_health_check(self):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "healthy"
        assert response.json()["service"] == "grades-service"

    @patch("app.main.get_db_session")
    def test_readiness_check(self, mock_db_dep):
        from app.database import get_db_session as real_dep
        mock_db = MagicMock()
        app.dependency_overrides[real_dep] = lambda: mock_db
        response = client.get("/ready")
        app.dependency_overrides.clear()
        assert response.status_code == 200


class TestGradeAccess:
    """Test RBAC enforcement on grade endpoints."""

    @patch("app.main.validate_token")
    def test_unauthenticated_request_returns_401(self, mock_validate):
        mock_validate.return_value = {"valid": False, "status_code": 401, "detail": "No token provided"}
        response = client.get("/api/v1/grades/STU-001")
        assert response.status_code == 401

    @patch("app.main.validate_token")
    def test_missing_bearer_prefix_returns_401(self, mock_validate):
        mock_validate.return_value = {"valid": False, "status_code": 401, "detail": "Invalid token"}
        response = client.get(
            "/api/v1/grades/STU-001",
            headers={"Authorization": "invalid-token"},
        )
        assert response.status_code == 401

    def test_student_cannot_access_other_student_grades(self):
        app.dependency_overrides[get_current_user] = override_user("STU-001", "student")
        response = client.get(
            "/api/v1/grades/STU-002",
            headers={"Authorization": "Bearer valid-token"},
        )
        app.dependency_overrides.clear()
        assert response.status_code == 403

    def test_student_cannot_create_grades(self):
        app.dependency_overrides[get_current_user] = override_user("STU-001", "student")
        response = client.post(
            "/api/v1/grades",
            json={
                "student_id": "STU-001",
                "course_id": "CS101",
                "semester": "Fall-2024",
                "grade_value": 4.0,
                "letter_grade": "A",
            },
            headers={"Authorization": "Bearer valid-token"},
        )
        app.dependency_overrides.clear()
        assert response.status_code == 403

    def test_student_cannot_delete_grades(self):
        app.dependency_overrides[get_current_user] = override_user("STU-001", "student")
        response = client.delete("/api/v1/grades/1", headers={"Authorization": "Bearer valid-token"})
        app.dependency_overrides.clear()
        assert response.status_code == 403

    def test_invalid_letter_grade_returns_422(self):
        app.dependency_overrides[get_current_user] = override_user("PROF-001", "professor")
        response = client.post(
            "/api/v1/grades",
            json={
                "student_id": "STU-001",
                "course_id": "CS101",
                "semester": "Fall-2024",
                "grade_value": 4.0,
                "letter_grade": "Z+",
            },
            headers={"Authorization": "Bearer valid-token"},
        )
        app.dependency_overrides.clear()
        assert response.status_code == 422

    def test_grade_value_out_of_range_returns_422(self):
        app.dependency_overrides[get_current_user] = override_user("PROF-001", "professor")
        response = client.post(
            "/api/v1/grades",
            json={
                "student_id": "STU-001",
                "course_id": "CS101",
                "semester": "Fall-2024",
                "grade_value": 9.9,
                "letter_grade": "A",
            },
            headers={"Authorization": "Bearer valid-token"},
        )
        app.dependency_overrides.clear()
        assert response.status_code == 422


class TestGradeCreation:
    """Test grade creation by authorized users, using an in-memory SQLite DB."""

    @patch("app.main.get_db_session")
    def test_professor_can_create_grade(self, mock_db_dep):
        from datetime import datetime as dt

        from app.database import get_db_session as real_dep

        mock_session = MagicMock()

        def _refresh(obj):
            obj.id = 1
            obj.created_at = dt.utcnow()

        mock_session.refresh.side_effect = _refresh
        app.dependency_overrides[real_dep] = lambda: mock_session
        app.dependency_overrides[get_current_user] = override_user("PROF-001", "professor")

        response = client.post(
            "/api/v1/grades",
            json={
                "student_id": "STU-001",
                "course_id": "CS101",
                "semester": "Fall-2024",
                "grade_value": 4.0,
                "letter_grade": "A",
            },
            headers={"Authorization": "Bearer valid-token"},
        )
        app.dependency_overrides.clear()
        assert response.status_code == 201
        assert mock_session.add.called
        assert mock_session.commit.called


class TestGPA:
    @patch("app.main.get_db_session")
    def test_gpa_with_no_grades_returns_zero(self, mock_db_dep):
        from app.database import get_db_session as real_dep

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = []
        app.dependency_overrides[real_dep] = lambda: mock_session
        app.dependency_overrides[get_current_user] = override_user("STU-001", "student")

        response = client.get("/api/v1/grades/STU-001/gpa", headers={"Authorization": "Bearer valid-token"})
        app.dependency_overrides.clear()
        assert response.status_code == 200
        assert response.json()["gpa"] == 0.0

    @patch("app.main.get_db_session")
    def test_gpa_calculation(self, mock_db_dep):
        from app.database import get_db_session as real_dep

        g1 = MagicMock(letter_grade="A", grade_value=4.0, credits=3)
        g2 = MagicMock(letter_grade="B", grade_value=3.0, credits=3)
        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = [g1, g2]
        app.dependency_overrides[real_dep] = lambda: mock_session
        app.dependency_overrides[get_current_user] = override_user("STU-001", "student")

        response = client.get("/api/v1/grades/STU-001/gpa", headers={"Authorization": "Bearer valid-token"})
        app.dependency_overrides.clear()
        assert response.status_code == 200
        # (4.0*3 + 3.0*3) / 6 = 3.5
        assert response.json()["gpa"] == 3.5


class TestAuditLogging:
    """Verify that security-relevant actions are logged."""

    @patch("app.main.log_audit_event")
    def test_unauthorized_access_is_logged(self, mock_audit):
        app.dependency_overrides[get_current_user] = override_user("STU-001", "student")
        client.get(
            "/api/v1/grades/STU-002",
            headers={"Authorization": "Bearer valid-token"},
        )
        app.dependency_overrides.clear()
        mock_audit.assert_called_once()
        call_args = mock_audit.call_args[0]
        assert "UNAUTHORIZED" in call_args[0]
