"""
Tests for Audit Service
Run: python -m pytest tests/ -v
"""
import os
from unittest.mock import MagicMock, patch

os.environ.setdefault("ENVIRONMENT", "dev")
os.environ.setdefault("INTERNAL_SERVICE_TOKEN", "test-internal-token")

import pytest
from fastapi.testclient import TestClient

with patch("boto3.client"):
    from app.main import app, get_current_user

client = TestClient(app)

# The app reads INTERNAL_SERVICE_TOKEN into a module-level constant at import
# time. `os.environ.setdefault` above is a no-op if the CI workflow (or any
# caller) already exported INTERNAL_SERVICE_TOKEN with a *different* value
# before this module runs -- setdefault only applies when the var is
# completely unset. Read the value actually in effect after the app import
# instead of hardcoding a string, so the header we send always matches what
# the app is really configured with, in CI and locally alike.
VALID_INTERNAL_TOKEN = os.environ["INTERNAL_SERVICE_TOKEN"]


def override_user(user_id: str, role: str):
    async def _override():
        return {"user_id": user_id, "role": role}
    return _override


class TestHealthEndpoints:
    def test_health_check(self):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["service"] == "audit-service"


class TestIngestion:
    def test_ingest_without_internal_token_rejected(self):
        response = client.post(
            "/api/v1/audit/events",
            json={"action": "READ", "resource_type": "grades", "source_service": "grades-service"},
        )
        assert response.status_code == 401

    @patch("app.main.archive_to_s3")
    def test_ingest_with_valid_token_succeeds(self, mock_archive):
        from datetime import datetime as dt

        from app.database import get_db_session as real_dep

        mock_session = MagicMock()

        def _refresh(obj):
            obj.id = 1
            obj.timestamp = dt.now()

        mock_session.refresh.side_effect = _refresh
        app.dependency_overrides[real_dep] = lambda: mock_session

        response = client.post(
            "/api/v1/audit/events",
            json={"action": "READ", "resource_type": "grades", "source_service": "grades-service"},
            headers={"X-Internal-Token": VALID_INTERNAL_TOKEN},
        )
        app.dependency_overrides.clear()
        assert response.status_code == 201
        mock_archive.assert_called_once()


class TestReadAccess:
    def test_non_admin_cannot_list_events(self):
        from app.database import get_db_session as real_dep

        app.dependency_overrides[real_dep] = lambda: MagicMock()
        app.dependency_overrides[get_current_user] = override_user("PROF-001", "professor")

        response = client.get("/api/v1/audit/events", headers={"Authorization": "Bearer valid-token"})
        app.dependency_overrides.clear()
        assert response.status_code == 403

    def test_admin_can_list_events(self):
        from app.database import get_db_session as real_dep

        mock_session = MagicMock()
        mock_session.query.return_value.order_by.return_value.limit.return_value.all.return_value = []
        app.dependency_overrides[real_dep] = lambda: mock_session
        app.dependency_overrides[get_current_user] = override_user("ADMIN-001", "admin")

        response = client.get("/api/v1/audit/events", headers={"Authorization": "Bearer valid-token"})
        app.dependency_overrides.clear()
        assert response.status_code == 200

    def test_non_admin_cannot_view_summary(self):
        from app.database import get_db_session as real_dep

        app.dependency_overrides[real_dep] = lambda: MagicMock()
        app.dependency_overrides[get_current_user] = override_user("STU-001", "student")

        response = client.get("/api/v1/audit/summary", headers={"Authorization": "Bearer valid-token"})
        app.dependency_overrides.clear()
        assert response.status_code == 403
