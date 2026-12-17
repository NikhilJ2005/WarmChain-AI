"""DynamoDB access. All Boto3 usage lives in this package.

Milestone A only needs a truthful connectivity check; the repositories for
lots, requests, tasks and operation receipts are added in Milestone B.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import Settings, get_settings

# Bounded, fast-failing retries: the API must answer within the HTTP API
# timeout, and conditional-check failures are never retried blindly.
_BOTO_CONFIG = Config(
    retries={"max_attempts": 3, "mode": "standard"},
    connect_timeout=2,
    read_timeout=5,
)


@lru_cache(maxsize=1)
def dynamodb_client():
    settings = get_settings()
    return boto3.client(
        "dynamodb",
        region_name=settings.region,
        endpoint_url=settings.dynamodb_endpoint_url,
        config=_BOTO_CONFIG,
    )


@dataclass(frozen=True)
class TableStatus:
    logical_name: str
    table_name: str
    status: str  # ACTIVE, CREATING, ... or MISSING / UNREACHABLE
    ok: bool


def check_tables(settings: Settings | None = None, client=None) -> list[TableStatus]:
    """Describe every configured table and report its real status.

    Never pretends: a missing table reports MISSING, a credential or network
    failure reports UNREACHABLE.
    """
    settings = settings or get_settings()
    client = client or dynamodb_client()
    results: list[TableStatus] = []
    for logical, physical in settings.tables.as_dict().items():
        try:
            desc = client.describe_table(TableName=physical)
            status = desc["Table"]["TableStatus"]
            results.append(TableStatus(logical, physical, status, status == "ACTIVE"))
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            status = "MISSING" if code == "ResourceNotFoundException" else "UNREACHABLE"
            results.append(TableStatus(logical, physical, status, False))
        except BotoCoreError:
            results.append(TableStatus(logical, physical, "UNREACHABLE", False))
    return results
