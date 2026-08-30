"""Thin client for validating bearer tokens against the auth-service.

Grades/Payments services do not hold the JWT signing secret themselves;
instead they call auth-service's /validate endpoint. This keeps the trust
boundary narrow (only one service can mint or truly verify tokens) at the
cost of one extra internal network hop per request, which is an acceptable
trade-off inside the cluster's private network.
"""

import os
from typing import Optional

import httpx

AUTH_SERVICE_URL = os.getenv("AUTH_SERVICE_URL", "http://auth-service")
AUTH_TIMEOUT_SECONDS = float(os.getenv("AUTH_TIMEOUT_SECONDS", "3"))


class AuthServiceUnavailable(Exception):
    """Raised when the auth-service cannot be reached at all (not just a 401)."""


def validate_token(authorization_header: Optional[str]) -> dict:
    """Call auth-service's /validate endpoint.

    Returns the decoded user context dict on success. Raises
    AuthServiceUnavailable on network/connection failures, or lets the
    caller inspect the response for 401s.
    """
    if not authorization_header:
        return {
            "valid": False,
            "status_code": 401,
            "detail": "Missing or invalid token",
        }

    try:
        with httpx.Client(timeout=AUTH_TIMEOUT_SECONDS) as client:
            response = client.post(
                f"{AUTH_SERVICE_URL}/api/v1/auth/validate",
                headers={"Authorization": authorization_header},
            )
    except httpx.RequestError as exc:
        raise AuthServiceUnavailable(str(exc)) from exc

    if response.status_code != 200:
        detail = "Invalid or expired token"
        try:
            detail = response.json().get("detail", detail)
        except ValueError:
            pass
        return {"valid": False, "status_code": response.status_code, "detail": detail}

    data = response.json()
    data["status_code"] = 200
    return data
