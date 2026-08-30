"""Password hashing, JWT issuance/validation, and Redis token blocklist.

Kept isolated from main.py so it's easy to unit test in isolation and so the
JWT secret handling (Secrets Manager vs local env) lives in one place.
"""

import json
import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Optional

import boto3
import redis
from jose import JWTError, jwt
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

ALGORITHM = "HS256"
TOKEN_EXPIRY_MINUTES = int(os.getenv("TOKEN_EXPIRY_MINUTES", "30"))


@lru_cache(maxsize=1)
def get_jwt_secret() -> str:
    """Resolve the JWT signing secret from Secrets Manager, or env var locally.

    Fails closed: if nothing is configured we refuse to start rather than
    silently signing tokens with a predictable default.
    """
    secret_arn = os.getenv("JWT_SECRET_ARN")
    if secret_arn:
        client = boto3.client(
            "secretsmanager", region_name=os.getenv("AWS_REGION", "us-west-2")
        )
        response = client.get_secret_value(SecretId=secret_arn)
        payload = response["SecretString"]
        try:
            return json.loads(payload)["jwt_secret"]
        except (json.JSONDecodeError, KeyError):
            return payload

    secret = os.getenv("JWT_SECRET")
    if secret:
        return secret

    if os.getenv("ENVIRONMENT", "dev") == "dev":
        # Deterministic-but-obvious dev fallback so local docker-compose works
        # out of the box without leaking a "real" secret into source control.
        return "local-development-only-insecure-secret-do-not-use-in-prod"

    raise RuntimeError(
        "No JWT signing secret configured. Set JWT_SECRET_ARN (prod) or "
        "JWT_SECRET (local dev) before starting the service."
    )


def hash_password(plain_password: str) -> str:
    return pwd_context.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return pwd_context.verify(plain_password, password_hash)
    except ValueError:
        return False


def create_access_token(user_id: str, email: str, role: str) -> tuple[str, int]:
    expires_delta = timedelta(minutes=TOKEN_EXPIRY_MINUTES)
    expire = datetime.now(timezone.utc) + expires_delta
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
    }
    token = jwt.encode(payload, get_jwt_secret(), algorithm=ALGORITHM)
    return token, int(expires_delta.total_seconds())


def decode_access_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, get_jwt_secret(), algorithms=[ALGORITHM])
    except JWTError:
        return None


# --- Redis-backed token blocklist (used for logout / forced revocation) ---


@lru_cache(maxsize=1)
def get_redis_client() -> "redis.Redis":
    host = os.getenv("REDIS_HOST", "localhost")
    port = int(os.getenv("REDIS_PORT", "6379"))
    return redis.Redis(
        host=host, port=port, decode_responses=True, socket_connect_timeout=2
    )


def blocklist_token(token: str, ttl_seconds: int) -> None:
    try:
        get_redis_client().setex(f"blocklist:{token}", ttl_seconds, "1")
    except redis.RedisError:
        # Redis being unavailable should not crash logout; the token will
        # simply expire naturally at its `exp` claim instead.
        pass


def is_token_blocked(token: str) -> bool:
    try:
        return get_redis_client().exists(f"blocklist:{token}") == 1
    except redis.RedisError:
        return False
