"""Shared fixtures: an in-memory DynamoDB (moto) with the same keys as template.yaml."""

from __future__ import annotations

import os

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

# Never touch a real account from unit/service tests.
os.environ.update(
    {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "AWS_REGION": "ap-southeast-2",
        "AWS_DEFAULT_REGION": "ap-southeast-2",
        "APP_STAGE": "test",
    }
)
os.environ.pop("AWS_PROFILE", None)
os.environ.pop("DYNAMODB_ENDPOINT_URL", None)

from app.repo.schema import create_tables  # noqa: E402


def _clear_caches() -> None:
    from app.config import get_settings
    from app.repo.dynamo import dynamodb_client

    get_settings.cache_clear()
    dynamodb_client.cache_clear()


@pytest.fixture
def aws():
    """Moto-backed AWS with no tables yet."""
    with mock_aws():
        _clear_caches()
        yield boto3.client("dynamodb", region_name="ap-southeast-2")
        _clear_caches()


@pytest.fixture
def ddb(aws):
    """Moto-backed AWS with all four WarmChain tables created."""
    from app.config import get_settings

    create_tables(aws, get_settings().tables.as_dict())
    return aws


@pytest.fixture
def client(ddb):
    from app.main import create_app

    return TestClient(create_app())


def headers(actor: str = "organizer:demo", key: str | None = None) -> dict[str, str]:
    """Mutation headers: a demo persona and a fresh (or given) Idempotency-Key."""
    import uuid

    return {"X-Actor": actor, "Idempotency-Key": key or str(uuid.uuid4())}


def count_items(ddb, logical: str) -> int:
    return ddb.scan(TableName=f"warmchain-test-{logical}", Select="COUNT")["Count"]


def snapshot(ddb) -> dict[str, list[dict]]:
    """All records in the three business tables, as plain dicts."""
    from app.repo.dynamo import from_item

    out = {}
    for logical in ("inventory", "requests", "tasks"):
        out[logical] = [from_item(i) for i in ddb.scan(TableName=f"warmchain-test-{logical}")["Items"]]
    return out


def assert_invariants(ddb) -> None:
    from app.domain.invariants import check_invariants

    s = snapshot(ddb)
    problems = check_invariants(s["inventory"], s["requests"], s["tasks"])
    assert problems == [], problems
