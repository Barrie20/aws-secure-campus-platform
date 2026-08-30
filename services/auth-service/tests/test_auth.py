"""
Tests for Auth Service - login, lockout, JWT validation, logout.
Run: python -m pytest tests/ -v
"""
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

os.environ.setdefault("JWT_SECRET", "test-secret-for-unit-tests")
os.environ.setdefault("ENVIRONMENT", "dev")

import pytest
from fastapi.testclient import TestClient

with patch("boto3.client"):
    from app.main import app
    from app.models import User
    from app.security import hash_password, verify_password, create_access_token, decode_access_token

client = TestClient(app)


class TestPasswordHashing:
    def test_hash_and_verify_roundtrip(self):
        hashed = hash_password("correct-horse-battery-staple")
        assert verify_password("correct-horse-battery-staple", hashed)

    def test_wrong_password_fails(self):
        hashed = hash_password("correct-horse-battery-staple")
        assert not verify_password("wrong-password", hashed)

    def test_garbage_hash_does_not_raise(self):
        assert not verify_password("anything", "not-a-real-hash")


class TestJWT:
    def test_create_and_decode_token(self):
        token, expires_in = create_access_token(user_id="42", email="a@b.com", role="student")
        assert expires_in > 0
        payload = decode_access_token(token)
        assert payload["sub"] == "42"
        assert payload["role"] == "student"

    def test_invalid_token_returns_none(self):
        assert decode_access_token("not-a-valid-jwt") is None


class TestHealthEndpoints:
    def test_health_check(self):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["service"] == "auth-service"


class TestLoginFlow:
    def _mock_user(self, **overrides):
        user = MagicMock(spec=User)
        user.id = 1
        user.email = "student@campus.edu"
        user.password_hash = hash_password("correct-password")
        user.role = "student"
        user.is_active = True
        user.failed_login_attempts = 0
        user.locked_until = None
        for k, v in overrides.items():
            setattr(user, k, v)
        return user

    @patch("app.main.get_db")
    def test_login_with_wrong_password_returns_401(self, mock_get_db):
        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = self._mock_user()
        app.dependency_overrides[mock_get_db] = lambda: mock_db

        from app.database import get_db as real_get_db
        app.dependency_overrides[real_get_db] = lambda: mock_db

        response = client.post(
            "/api/v1/auth/login",
            json={"email": "student@campus.edu", "password": "wrong-password"},
        )
        app.dependency_overrides.clear()
        assert response.status_code == 401

    @patch("app.main.get_db")
    def test_login_success_returns_token(self, mock_get_db):
        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = self._mock_user()

        from app.database import get_db as real_get_db
        app.dependency_overrides[real_get_db] = lambda: mock_db

        response = client.post(
            "/api/v1/auth/login",
            json={"email": "student@campus.edu", "password": "correct-password"},
        )
        app.dependency_overrides.clear()
        assert response.status_code == 200
        body = response.json()
        assert body["user_role"] == "student"
        assert body["access_token"]

    @patch("app.main.get_db")
    def test_locked_account_returns_423(self, mock_get_db):
        mock_db = MagicMock()
        future = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=10)
        mock_db.query.return_value.filter.return_value.first.return_value = self._mock_user(locked_until=future)

        from app.database import get_db as real_get_db
        app.dependency_overrides[real_get_db] = lambda: mock_db

        response = client.post(
            "/api/v1/auth/login",
            json={"email": "student@campus.edu", "password": "correct-password"},
        )
        app.dependency_overrides.clear()
        assert response.status_code == 423

    def test_login_missing_password_returns_422(self):
        response = client.post("/api/v1/auth/login", json={"email": "a@b.com", "password": ""})
        assert response.status_code == 422


class TestTokenValidation:
    def test_validate_without_header_returns_401(self):
        response = client.post("/api/v1/auth/validate")
        assert response.status_code == 401

    def test_validate_valid_token_succeeds(self):
        token, _ = create_access_token(user_id="7", email="prof@campus.edu", role="professor")
        response = client.post(
            "/api/v1/auth/validate",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["role"] == "professor"

    def test_validate_garbage_token_returns_401(self):
        response = client.post(
            "/api/v1/auth/validate",
            headers={"Authorization": "Bearer garbage"},
        )
        assert response.status_code == 401


class TestLogout:
    @patch("app.main.blocklist_token")
    def test_logout_blocklists_token(self, mock_blocklist):
        token, _ = create_access_token(user_id="1", email="a@b.com", role="student")
        response = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        mock_blocklist.assert_called_once()
