"""
Tests for Payments Service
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
        assert response.json()["service"] == "payments-service"

    @patch("app.main.get_db_session")
    def test_readiness_check(self, mock_db_dep):
        from app.database import get_db_session as real_dep
        app.dependency_overrides[real_dep] = lambda: MagicMock()
        response = client.get("/ready")
        app.dependency_overrides.clear()
        assert response.status_code == 200


class TestPaymentRBAC:
    def test_unauthenticated_request_returns_401(self):
        response = client.post(
            "/api/v1/payments",
            json={"student_id": "STU-001", "fee_type": "tuition", "amount": 100.0, "semester": "Fall-2024"},
        )
        assert response.status_code == 401

    def test_student_cannot_pay_for_another_student(self):
        app.dependency_overrides[get_current_user] = override_user("STU-001", "student")
        response = client.post(
            "/api/v1/payments",
            json={"student_id": "STU-002", "fee_type": "tuition", "amount": 100.0, "semester": "Fall-2024"},
            headers={"Authorization": "Bearer valid-token"},
        )
        app.dependency_overrides.clear()
        assert response.status_code == 403

    def test_student_cannot_view_others_balance(self):
        app.dependency_overrides[get_current_user] = override_user("STU-001", "student")
        response = client.get("/api/v1/payments/balance/STU-002", headers={"Authorization": "Bearer valid-token"})
        app.dependency_overrides.clear()
        assert response.status_code == 403

    def test_student_cannot_view_overdue_report(self):
        app.dependency_overrides[get_current_user] = override_user("STU-001", "student")
        response = client.get("/api/v1/payments/overdue", headers={"Authorization": "Bearer valid-token"})
        app.dependency_overrides.clear()
        assert response.status_code == 403

    def test_finance_can_view_overdue_report(self):
        from app.database import get_db_session as real_dep

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = []
        app.dependency_overrides[real_dep] = lambda: mock_session
        app.dependency_overrides[get_current_user] = override_user("FIN-001", "finance")

        response = client.get("/api/v1/payments/overdue", headers={"Authorization": "Bearer valid-token"})
        app.dependency_overrides.clear()
        assert response.status_code == 200
        assert response.json()["total_outstanding"] == 0.0

    def test_negative_amount_rejected(self):
        app.dependency_overrides[get_current_user] = override_user("STU-001", "student")
        response = client.post(
            "/api/v1/payments",
            json={"student_id": "STU-001", "fee_type": "tuition", "amount": -50.0, "semester": "Fall-2024"},
            headers={"Authorization": "Bearer valid-token"},
        )
        app.dependency_overrides.clear()
        assert response.status_code == 422

    def test_invalid_fee_type_rejected(self):
        app.dependency_overrides[get_current_user] = override_user("STU-001", "student")
        response = client.post(
            "/api/v1/payments",
            json={"student_id": "STU-001", "fee_type": "not-a-real-fee", "amount": 50.0, "semester": "Fall-2024"},
            headers={"Authorization": "Bearer valid-token"},
        )
        app.dependency_overrides.clear()
        assert response.status_code == 422


class TestPaymentProcessing:
    @patch("app.main.send_payment_notification")
    def test_student_can_pay_for_self(self, mock_notify):
        from datetime import datetime as dt

        from app.database import get_db_session as real_dep

        mock_session = MagicMock()

        def _refresh(obj):
            obj.id = 1
            obj.created_at = dt.now()

        mock_session.refresh.side_effect = _refresh
        app.dependency_overrides[real_dep] = lambda: mock_session
        app.dependency_overrides[get_current_user] = override_user("STU-001", "student")

        response = client.post(
            "/api/v1/payments",
            json={"student_id": "STU-001", "fee_type": "tuition", "amount": 500.0, "semester": "Fall-2024"},
            headers={"Authorization": "Bearer valid-token"},
        )
        app.dependency_overrides.clear()
        assert response.status_code == 201
        body = response.json()
        assert body["status"] == "completed"
        assert body["transaction_id"].startswith("TXN-")
        mock_notify.assert_called_once()

    def test_finance_can_pay_on_behalf_of_student(self):
        from datetime import datetime as dt

        from app.database import get_db_session as real_dep

        mock_session = MagicMock()

        def _refresh(obj):
            obj.id = 2
            obj.created_at = dt.now()

        mock_session.refresh.side_effect = _refresh
        app.dependency_overrides[real_dep] = lambda: mock_session
        app.dependency_overrides[get_current_user] = override_user("FIN-001", "finance")

        response = client.post(
            "/api/v1/payments",
            json={"student_id": "STU-002", "fee_type": "library", "amount": 200.0, "semester": "Fall-2024"},
            headers={"Authorization": "Bearer valid-token"},
        )
        app.dependency_overrides.clear()
        assert response.status_code == 201
