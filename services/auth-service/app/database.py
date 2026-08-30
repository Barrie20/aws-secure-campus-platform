"""Database engine/session setup for the Auth Service.

Credentials are pulled from AWS Secrets Manager in any deployed environment
(dev/prod) and fall back to plain environment variables for local
docker-compose development, so nothing sensitive needs to be hardcoded or
committed to the repo.
"""

import json
import os
from functools import lru_cache

import boto3
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()


@lru_cache(maxsize=1)
def get_db_credentials() -> dict:
    """Fetch DB credentials from Secrets Manager, or local env vars in dev."""
    secret_arn = os.getenv("DB_SECRET_ARN")
    if not secret_arn:
        return {
            "host": os.getenv("DB_HOST", "localhost"),
            "port": int(os.getenv("DB_PORT", "5432")),
            "dbname": os.getenv("DB_NAME", "campus_db"),
            "username": os.getenv("DB_USER", "campus_admin"),
            "password": os.getenv("DB_PASSWORD", "localdev123"),
        }

    client = boto3.client(
        "secretsmanager", region_name=os.getenv("AWS_REGION", "us-west-2")
    )
    response = client.get_secret_value(SecretId=secret_arn)
    return json.loads(response["SecretString"])


@lru_cache(maxsize=1)
def get_engine():
    creds = get_db_credentials()
    db_url = (
        f"postgresql://{creds['username']}:{creds['password']}"
        f"@{creds['host']}:{creds['port']}/{creds['dbname']}"
    )
    return create_engine(db_url, pool_size=5, max_overflow=10, pool_pre_ping=True)


def get_session_factory():
    return sessionmaker(bind=get_engine(), autoflush=False, autocommit=False)


def get_db():
    """FastAPI dependency that yields a request-scoped DB session."""
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
