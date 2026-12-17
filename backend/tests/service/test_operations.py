"""The idempotent operation runner under races and transient failures."""

import json
import uuid

import pytest

from app.errors import Conflict, ServiceUnavailable
from app.repo.dynamo import Store, TransactionCancelled, TxWrite, to_item
from app.services.operations import Actor, OperationContext, Planned, run_operation

ACTOR = Actor("organizer", "demo")


def _plan_put(store, key="LOT-X"):
    def plan():
        return Planned(
            writes=[
                TxWrite(
                    item={
                        "Put": {
                            "TableName": store.table("inventory"),
                            "Item": to_item({"lot_id": key, "available_qty": 1}),
                            "ConditionExpression": "attribute_not_exists(lot_id)",
                        }
                    },
                    conflict_code="DUPLICATE_LOT",
                    conflict_message="dup",
                )
            ],
            result={"ok": True},
            entity_ids=[key],
            summary="test",
        )

    return plan


def test_business_condition_failure_maps_to_its_conflict_and_leaves_no_receipt(ddb):
    store = Store()
    run_operation(store, OperationContext(str(uuid.uuid4()), ACTOR, "t", {"n": 1}), _plan_put(store))
    key = str(uuid.uuid4())
    with pytest.raises(Conflict) as exc:
        run_operation(store, OperationContext(key, ACTOR, "t", {"n": 2}), _plan_put(store))
    assert exc.value.code == "DUPLICATE_LOT"
    assert store.get("operations", {"operation_id": key}) is None


def test_transaction_conflict_is_retried_with_fresh_plan(ddb, monkeypatch):
    store = Store()
    real = store.transact
    calls = {"transact": 0, "plan": 0}

    def flaky(writes):
        calls["transact"] += 1
        if calls["transact"] == 1:
            raise TransactionCancelled(["TransactionConflict", "None"])
        return real(writes)

    monkeypatch.setattr(store, "transact", flaky)
    inner = _plan_put(store)

    def counting_plan():
        calls["plan"] += 1
        return inner()

    result = run_operation(store, OperationContext(str(uuid.uuid4()), ACTOR, "t", {}), counting_plan)
    assert result.attempts == 2
    assert calls == {"transact": 2, "plan": 2}


def test_persistent_transaction_conflict_becomes_409(ddb, monkeypatch):
    store = Store()

    def always(writes):
        raise TransactionCancelled(["TransactionConflict", "None"])

    monkeypatch.setattr(store, "transact", always)
    with pytest.raises(Conflict) as exc:
        run_operation(store, OperationContext(str(uuid.uuid4()), ACTOR, "t", {}), _plan_put(store))
    assert exc.value.code == "CONCURRENT_UPDATE"


def test_same_key_racing_request_is_answered_from_the_winners_receipt(ddb, monkeypatch):
    """Two requests with one key pass the initial receipt check together; the
    loser's transaction fails on the receipt condition and must replay."""
    store = Store()
    key = str(uuid.uuid4())
    ctx = OperationContext(key, ACTOR, "t", {"n": 1})

    def winner_commits_first(writes):
        receipt = writes[-1].item["Put"]["Item"]
        ddb.put_item(TableName=store.table("operations"), Item={**receipt, "result": {"S": json.dumps({"winner": True})}})
        raise TransactionCancelled(["None", "ConditionalCheckFailed"])

    monkeypatch.setattr(store, "transact", winner_commits_first)
    result = run_operation(store, ctx, _plan_put(store))
    assert result.replayed is True
    assert result.body == {"winner": True}


def test_unexpected_cancellation_is_503(ddb, monkeypatch):
    store = Store()

    def throttled(writes):
        raise TransactionCancelled(["ThrottlingError", "None"])

    monkeypatch.setattr(store, "transact", throttled)
    with pytest.raises(ServiceUnavailable):
        run_operation(store, OperationContext(str(uuid.uuid4()), ACTOR, "t", {}), _plan_put(store))
