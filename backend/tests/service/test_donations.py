"""T01 (valid/invalid input), T06 (duplicate retry) and role checks for donation intake."""

import uuid

import pytest

from tests.conftest import count_items, headers

ROW = {"collection_point": "central", "item_type": "blanket", "quantity": 35}


def confirm(client, rows, **kw):
    return client.post("/api/v1/donations/confirm", json={"rows": rows}, headers=headers(**kw))


def test_confirm_creates_one_lot_per_row_and_inventory_totals(client, ddb):
    rows = [
        ROW,
        {"collection_point": "central", "item_type": "jacket", "quantity": 12},
        {"collection_point": "north", "item_type": "blanket", "quantity": 20, "source_ref": "school drive"},
    ]
    res = confirm(client, rows)
    assert res.status_code == 201
    lots = res.json()["lots"]
    assert [lot["accepted_qty"] for lot in lots] == [35, 12, 20]
    for lot in lots:
        assert lot["available_qty"] == lot["accepted_qty"]
        assert lot["reserved_qty"] == lot["delivered_qty"] == 0
        assert lot["version"] == 1
        assert lot["lot_id"].startswith("LOT-")

    inv = client.get("/api/v1/inventory").json()
    assert len(inv["lots"]) == 3
    assert inv["totals_by_item"]["blanket"]["available_qty"] == 55
    assert inv["totals_by_point"]["central"]["accepted_qty"] == 47
    # One receipt for the whole confirmation, written in the same transaction.
    assert count_items(ddb, "operations") == 1


def test_inventory_filters(client):
    confirm(client, [ROW, {"collection_point": "north", "item_type": "sweater", "quantity": 18}])
    only_north = client.get("/api/v1/inventory", params={"collection_point": "north"}).json()
    assert [lot["item_type"] for lot in only_north["lots"]] == ["sweater"]
    assert client.get("/api/v1/inventory", params={"item_type": "scarf"}).status_code == 422


@pytest.mark.parametrize(
    "bad_row",
    [
        {**ROW, "quantity": 0},
        {**ROW, "quantity": -5},
        {**ROW, "quantity": 1.5},
        {**ROW, "quantity": "35"},
        {**ROW, "quantity": True},
        {**ROW, "quantity": 10_001},
        {**ROW, "item_type": "scarf"},
        {**ROW, "collection_point": "mars"},
        {"collection_point": "central", "item_type": "blanket"},
        {**ROW, "unexpected": "field"},
    ],
    ids=["zero", "negative", "fraction", "string", "bool", "too-large", "unknown-item", "unknown-point", "missing-qty", "extra-field"],
)
def test_invalid_rows_are_rejected_and_write_nothing(client, ddb, bad_row):
    # A valid row next to the invalid one must not be saved either.
    res = confirm(client, [ROW, bad_row])
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "VALIDATION_ERROR"
    assert count_items(ddb, "inventory") == 0
    assert count_items(ddb, "operations") == 0


def test_empty_and_oversized_batches_rejected(client, ddb):
    assert confirm(client, []).status_code == 422
    assert confirm(client, [ROW] * 21).status_code == 422
    assert count_items(ddb, "inventory") == 0


def test_same_key_same_payload_is_replayed_not_reapplied(client, ddb):
    key = str(uuid.uuid4())
    first = confirm(client, [ROW], key=key)
    second = confirm(client, [ROW], key=key)
    assert first.status_code == second.status_code == 201
    assert second.json() == first.json()
    assert second.headers.get("Idempotent-Replayed") == "true"
    assert "Idempotent-Replayed" not in first.headers
    assert count_items(ddb, "inventory") == 1
    assert client.get("/api/v1/inventory").json()["totals_by_item"]["blanket"]["accepted_qty"] == 35


def test_same_key_different_payload_is_a_conflict(client, ddb):
    key = str(uuid.uuid4())
    confirm(client, [ROW], key=key)
    res = confirm(client, [{**ROW, "quantity": 99}], key=key)
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert count_items(ddb, "inventory") == 1


def test_volunteer_cannot_record_donations(client, ddb):
    res = confirm(client, [ROW], actor="volunteer:v1")
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "ORGANIZER_ONLY"
    assert count_items(ddb, "inventory") == 0


def test_missing_actor_and_missing_or_bad_key(client, ddb):
    url = "/api/v1/donations/confirm"
    body = {"rows": [ROW]}
    assert client.post(url, json=body, headers={"Idempotency-Key": str(uuid.uuid4())}).status_code == 401
    bad_actor = client.post(url, json=body, headers={"X-Actor": "admin", "Idempotency-Key": str(uuid.uuid4())})
    assert bad_actor.json()["error"]["code"] == "ACTOR_INVALID"
    no_key = client.post(url, json=body, headers={"X-Actor": "organizer:demo"})
    assert (no_key.status_code, no_key.json()["error"]["code"]) == (400, "IDEMPOTENCY_KEY_REQUIRED")
    bad_key = client.post(url, json=body, headers={"X-Actor": "organizer:demo", "Idempotency-Key": "abc"})
    assert bad_key.json()["error"]["code"] == "IDEMPOTENCY_KEY_INVALID"
    assert count_items(ddb, "inventory") == 0
