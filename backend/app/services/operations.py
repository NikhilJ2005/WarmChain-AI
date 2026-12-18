"""Idempotent, atomic mutations.

Every state change is one DynamoDB transaction that includes a receipt in the
operations table, keyed by the client's Idempotency-Key:

    business writes (each guarded by conditions)  +  Put receipt IF NOT EXISTS

So either the change and its receipt are both stored, or neither is. Replaying
the same key with the same payload returns the stored result without applying
anything; the same key with a different payload is a 409.
"""

from __future__ import annotations

import hashlib
import json
import random
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Callable

from app.errors import Conflict, ServiceUnavailable
from app.repo.dynamo import (
    Store,
    StoreUnavailable,
    TransactionCancelled,
    TxWrite,
    to_item,
)

MAX_ATTEMPTS = 3  # only for TransactionConflict (another transaction touched the same item)


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def units(quantity: int, item: str) -> str:
    """'1 blanket', '60 blankets' for audit summaries."""
    return f"{quantity} {item}{'' if quantity == 1 else 's'}"


def short_hash(*parts: str, length: int = 10) -> str:
    return hashlib.sha256(":".join(parts).encode()).hexdigest()[:length].upper()


@dataclass(frozen=True)
class Actor:
    role: str  # organizer | volunteer
    id: str

    def __str__(self) -> str:
        return f"{self.role}:{self.id}"


@dataclass(frozen=True)
class OperationContext:
    operation_id: str  # the client's Idempotency-Key (UUID)
    actor: Actor
    action: str  # e.g. donation.confirm
    payload: dict[str, Any]

    @property
    def payload_hash(self) -> str:
        canonical = json.dumps(
            {"action": self.action, "actor": str(self.actor), "payload": self.payload},
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass
class Planned:
    """What a service wants to commit, and what to answer once it is committed."""

    writes: list[TxWrite]
    result: dict[str, Any]
    entity_ids: list[str]
    summary: str
    status_code: int = 200


@dataclass
class OperationResult:
    status_code: int
    body: dict[str, Any]
    replayed: bool = False
    attempts: int = 1
    extra: dict[str, Any] = field(default_factory=dict)


def run_operation(store: Store, ctx: OperationContext, plan: Callable[[], Planned]) -> OperationResult:
    """Plan (reading fresh state) and commit atomically with a receipt.

    `plan` is called again on each attempt so a retry after a transaction
    conflict re-reads current records instead of reusing stale ones.
    """
    existing = store.get("operations", {"operation_id": ctx.operation_id})
    if existing:
        return _replay(existing, ctx)

    for attempt in range(1, MAX_ATTEMPTS + 1):
        planned = plan()
        receipt = _receipt_write(store, ctx, planned)
        writes = [*planned.writes, receipt]
        try:
            store.transact(writes)
            return OperationResult(planned.status_code, planned.result, attempts=attempt)
        except TransactionCancelled as cancelled:
            reasons = cancelled.reasons
            receipt_reason = reasons[-1] if len(reasons) == len(writes) else "None"
            if receipt_reason == "ConditionalCheckFailed":
                # A concurrent request with the same key committed first.
                return _replay(_must_get_receipt(store, ctx), ctx)
            for write, reason in zip(planned.writes, reasons):
                if reason == "ConditionalCheckFailed":
                    raise Conflict(write.conflict_message, code=write.conflict_code, details=write.conflict_details)
            if "TransactionConflict" in reasons and attempt < MAX_ATTEMPTS:
                time.sleep(random.uniform(0.02, 0.08) * attempt)
                continue
            if "TransactionConflict" in reasons:
                raise Conflict(
                    "Another change touched the same records at the same moment. Refresh and try again.",
                    code="CONCURRENT_UPDATE",
                )
            raise ServiceUnavailable(f"DynamoDB cancelled the transaction ({', '.join(reasons)}). Try again.")
        except StoreUnavailable as exc:
            raise ServiceUnavailable(f"The database is temporarily unavailable ({exc}). Try again.") from exc
    raise AssertionError("unreachable")


def _receipt_write(store: Store, ctx: OperationContext, planned: Planned) -> TxWrite:
    receipt = {
        "operation_id": ctx.operation_id,
        "action": ctx.action,
        "actor": str(ctx.actor),
        "actor_role": ctx.actor.role,
        "payload_hash": ctx.payload_hash,
        "status_code": planned.status_code,
        "result": json.dumps(planned.result, separators=(",", ":")),
        "entity_ids": planned.entity_ids,
        "summary": planned.summary,
        "created_at": now_iso(),
    }
    return TxWrite(
        item={
            "Put": {
                "TableName": store.table("operations"),
                "Item": to_item(receipt),
                "ConditionExpression": "attribute_not_exists(operation_id)",
            }
        },
        conflict_code="IDEMPOTENCY_KEY_REUSED",
        conflict_message="This Idempotency-Key was already used.",
    )


def _must_get_receipt(store: Store, ctx: OperationContext) -> dict[str, Any]:
    item = store.get("operations", {"operation_id": ctx.operation_id})
    if not item:  # receipts are never deleted, so this would be a bug
        raise ServiceUnavailable("Operation receipt could not be read back. Try again.")
    return item


def _replay(receipt: dict[str, Any], ctx: OperationContext) -> OperationResult:
    if receipt.get("payload_hash") != ctx.payload_hash:
        raise Conflict(
            "This Idempotency-Key was already used for a different request.",
            code="IDEMPOTENCY_KEY_REUSED",
            details={"original_action": receipt.get("action")},
        )
    return OperationResult(int(receipt["status_code"]), json.loads(receipt["result"]), replayed=True)
