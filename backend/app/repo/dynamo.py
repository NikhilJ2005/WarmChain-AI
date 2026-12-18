"""DynamoDB access. All Boto3 usage lives in this package.

Services never talk to Boto3 directly: they describe writes as `TxWrite`s
(each carrying the domain error to report if its condition fails) and
`Store.transact` commits them as one TransactWriteItems call.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from typing import Any

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import Settings, get_settings

# Bounded, fast-failing retries: the API must answer within the HTTP API
# timeout. Botocore retries throttling/timeouts; it never retries a
# cancelled transaction, which is decided in app code.
_BOTO_CONFIG = Config(
    retries={"max_attempts": 3, "mode": "standard"},
    connect_timeout=2,
    read_timeout=5,
)

_SER = TypeSerializer()
_DE = TypeDeserializer()


@lru_cache(maxsize=1)
def dynamodb_client():
    settings = get_settings()
    return boto3.client(
        "dynamodb",
        region_name=settings.region,
        endpoint_url=settings.dynamodb_endpoint_url,
        config=_BOTO_CONFIG,
    )


# ---------- (de)serialization ----------


def to_attr(value: Any) -> dict:
    return _SER.serialize(value)


def to_item(data: dict[str, Any]) -> dict[str, dict]:
    """Python dict -> DynamoDB item. None values are omitted, not stored as NULL."""
    return {k: _SER.serialize(v) for k, v in data.items() if v is not None}


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def from_item(item: dict[str, dict]) -> dict[str, Any]:
    """DynamoDB item -> Python dict with ints instead of Decimals."""
    return {k: _plain(_DE.deserialize(v)) for k, v in item.items()}


# ---------- transactions ----------


@dataclass(frozen=True)
class TxWrite:
    """One TransactWriteItems entry plus the domain error its condition guards."""

    item: dict  # {"Put": {...}} | {"Update": {...}} | {"ConditionCheck": {...}}
    conflict_code: str
    conflict_message: str
    conflict_details: dict | None = None


class TransactionCancelled(Exception):
    """DynamoDB rejected the whole transaction; nothing was written."""

    def __init__(self, reasons: list[str]):
        super().__init__(f"transaction cancelled: {reasons}")
        self.reasons = reasons  # one code per TransactItem, "None" when that item was fine


class StoreUnavailable(Exception):
    """Transient AWS failure (throttling, timeouts, service errors)."""


_TRANSIENT_CODES = {
    "ThrottlingException",
    "ProvisionedThroughputExceededException",
    "RequestLimitExceeded",
    "InternalServerError",
    "ServiceUnavailable",
    "TransactionInProgressException",
}


class Store:
    def __init__(self, settings: Settings | None = None, client=None):
        self.settings = settings or get_settings()
        self.client = client or dynamodb_client()
        self.tables = self.settings.tables.as_dict()

    def table(self, logical: str) -> str:
        return self.tables[logical]

    def get(self, logical: str, key: dict[str, str]) -> dict[str, Any] | None:
        """Strongly consistent read of one item by its string key."""
        try:
            res = self.client.get_item(
                TableName=self.table(logical),
                Key={k: {"S": v} for k, v in key.items()},
                ConsistentRead=True,
            )
        except ClientError as exc:
            raise _translate(exc) from exc
        except BotoCoreError as exc:
            raise StoreUnavailable(str(exc)) from exc
        item = res.get("Item")
        return from_item(item) if item else None

    def scan_all(self, logical: str, max_items: int = 2000) -> list[dict[str, Any]]:
        """Bounded full scan. Fine for the demo's small tables; production needs
        access-pattern-specific indexes instead (documented limitation)."""
        items: list[dict[str, Any]] = []
        kwargs: dict[str, Any] = {"TableName": self.table(logical), "ConsistentRead": True}
        try:
            while len(items) < max_items:
                res = self.client.scan(**kwargs)
                items.extend(from_item(i) for i in res.get("Items", []))
                if "LastEvaluatedKey" not in res:
                    break
                kwargs["ExclusiveStartKey"] = res["LastEvaluatedKey"]
        except ClientError as exc:
            raise _translate(exc) from exc
        except BotoCoreError as exc:
            raise StoreUnavailable(str(exc)) from exc
        return items[:max_items]

    def query_index(self, logical: str, index: str, key_name: str, key_value: str, max_items: int = 2000) -> list[dict[str, Any]]:
        """All items whose index partition key equals key_value (bounded)."""
        items: list[dict[str, Any]] = []
        kwargs: dict[str, Any] = {
            "TableName": self.table(logical),
            "IndexName": index,
            "KeyConditionExpression": "#k = :v",
            "ExpressionAttributeNames": {"#k": key_name},
            "ExpressionAttributeValues": {":v": {"S": key_value}},
        }
        try:
            while len(items) < max_items:
                res = self.client.query(**kwargs)
                items.extend(from_item(i) for i in res.get("Items", []))
                if "LastEvaluatedKey" not in res:
                    break
                kwargs["ExclusiveStartKey"] = res["LastEvaluatedKey"]
        except ClientError as exc:
            raise _translate(exc) from exc
        except BotoCoreError as exc:
            raise StoreUnavailable(str(exc)) from exc
        return items[:max_items]

    def delete_all(self, logical: str) -> int:
        """Delete every item in a table (demo reset only). Returns the number deleted."""
        from app.repo.schema import TABLE_KEYS

        key = TABLE_KEYS[logical]
        table = self.table(logical)
        deleted = 0
        kwargs: dict[str, Any] = {"TableName": table, "ProjectionExpression": "#k", "ExpressionAttributeNames": {"#k": key}}
        try:
            while True:
                res = self.client.scan(**kwargs)
                keys = [{key: item[key]} for item in res.get("Items", [])]
                for i in range(0, len(keys), 25):
                    pending = [{"DeleteRequest": {"Key": k}} for k in keys[i : i + 25]]
                    for attempt in range(6):
                        out = self.client.batch_write_item(RequestItems={table: pending})
                        pending = out.get("UnprocessedItems", {}).get(table, [])
                        if not pending:
                            break
                        time.sleep(0.05 * 2**attempt)
                    if pending:
                        raise StoreUnavailable(f"could not delete {len(pending)} items from {logical}")
                deleted += len(keys)
                if "LastEvaluatedKey" not in res:
                    break
                kwargs["ExclusiveStartKey"] = res["LastEvaluatedKey"]
        except ClientError as exc:
            raise _translate(exc) from exc
        except BotoCoreError as exc:
            raise StoreUnavailable(str(exc)) from exc
        return deleted

    def transact(self, writes: list[TxWrite]) -> None:
        """Commit all writes atomically, or raise TransactionCancelled with per-item reasons.

        No ClientRequestToken on purpose: every transaction carries its own
        receipt Put guarded by attribute_not_exists, so a retry of a call whose
        outcome was unknown (timeout) fails on the receipt and is answered from
        it. A token would add a 10-minute window that rejects legitimate client
        retries, whose rebuilt parameters (timestamps) differ.
        """
        try:
            self.client.transact_write_items(TransactItems=[w.item for w in writes])
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code == "TransactionCanceledException":
                reasons = [r.get("Code", "None") for r in exc.response.get("CancellationReasons", [])]
                raise TransactionCancelled(reasons) from exc
            raise _translate(exc) from exc
        except BotoCoreError as exc:
            raise StoreUnavailable(str(exc)) from exc


def _translate(exc: ClientError) -> Exception:
    code = exc.response.get("Error", {}).get("Code", "")
    if code in _TRANSIENT_CODES:
        return StoreUnavailable(code)
    return exc


# ---------- health ----------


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
