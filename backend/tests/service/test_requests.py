"""Shelter requests: create, allocation order, versioned edits (T09) and replays."""

import uuid

import pytest

from tests.conftest import count_items, headers

BASE = {"shelter_id": "shelter-a", "item_type": "blanket", "requested_qty": 60, "priority": "urgent"}


def create(client, **overrides):
    res = client.post("/api/v1/requests", json={**BASE, **overrides}, headers=headers())
    assert res.status_code == 201, res.text
    return res.json()


def patch(client, request_id, body, **kw):
    return client.patch(f"/api/v1/requests/{request_id}", json=body, headers=headers(**kw))


def test_create_and_get(client):
    req = create(client, preferred_point="central")
    assert req["request_id"].startswith("REQ-")
    assert req["shelter_name"] == "Riverside Night Shelter"
    assert (req["reserved_qty"], req["delivered_qty"], req["remaining_need"], req["version"]) == (0, 0, 60, 1)
    assert client.get(f"/api/v1/requests/{req['request_id']}").json() == req


def test_get_unknown_request_is_404(client):
    res = client.get("/api/v1/requests/REQ-0000000000")
    assert (res.status_code, res.json()["error"]["code"]) == (404, "REQUEST_NOT_FOUND")
    assert client.get("/api/v1/requests/not-an-id").status_code == 422


def test_list_is_in_allocation_order(client):
    c = create(client, shelter_id="shelter-c", priority="normal", requested_qty=50)
    b = create(client, shelter_id="shelter-b", priority="high", requested_qty=40)
    a = create(client, shelter_id="shelter-a", priority="urgent", requested_qty=60)
    order = [r["request_id"] for r in client.get("/api/v1/requests").json()["requests"]]
    assert order == [a["request_id"], b["request_id"], c["request_id"]]


@pytest.mark.parametrize(
    "bad",
    [
        {"shelter_id": "shelter-z"},
        {"requested_qty": 0},
        {"requested_qty": 2.5},
        {"priority": "asap"},
        {"preferred_point": "mars"},
        {"item_type": "scarf"},
    ],
)
def test_invalid_create_rejected(client, ddb, bad):
    res = client.post("/api/v1/requests", json={**BASE, **bad}, headers=headers())
    assert res.status_code == 422
    assert count_items(ddb, "requests") == 0


def test_update_bumps_version_and_records_receipt(client, ddb):
    req = create(client)
    res = patch(client, req["request_id"], {"expected_version": 1, "requested_qty": 70, "priority": "high"})
    assert res.status_code == 200
    body = res.json()
    assert (body["requested_qty"], body["priority"], body["version"], body["remaining_need"]) == (70, "high", 2, 70)
    assert client.get(f"/api/v1/requests/{req['request_id']}").json()["version"] == 2
    assert count_items(ddb, "operations") == 2  # create + update


def test_stale_version_is_rejected_and_writes_nothing(client, ddb):
    req = create(client)
    patch(client, req["request_id"], {"expected_version": 1, "requested_qty": 70})
    res = patch(client, req["request_id"], {"expected_version": 1, "requested_qty": 80})
    assert res.status_code == 409
    err = res.json()["error"]
    assert err["code"] == "STALE_VERSION"
    assert err["details"] == {"expected_version": 1, "current_version": 2}
    assert client.get(f"/api/v1/requests/{req['request_id']}").json()["requested_qty"] == 70
    assert count_items(ddb, "operations") == 2  # failed attempt left no receipt


def _simulate_commitment(ddb, request_id, reserved, delivered):
    """Approvals/deliveries arrive in Milestones C-D; set counters directly for now."""
    ddb.update_item(
        TableName="warmchain-test-requests",
        Key={"request_id": {"S": request_id}},
        UpdateExpression="SET reserved_qty = :r, delivered_qty = :d",
        ExpressionAttributeValues={":r": {"N": str(reserved)}, ":d": {"N": str(delivered)}},
    )


def test_cannot_reduce_below_reserved_plus_delivered(client, ddb):
    req = create(client)  # 60
    _simulate_commitment(ddb, req["request_id"], reserved=30, delivered=10)
    res = patch(client, req["request_id"], {"expected_version": 1, "requested_qty": 39})
    assert res.status_code == 409
    err = res.json()["error"]
    assert err["code"] == "DEMAND_BELOW_COMMITTED"
    assert err["details"]["minimum_allowed"] == 40
    ok = patch(client, req["request_id"], {"expected_version": 1, "requested_qty": 40})
    assert ok.status_code == 200
    assert ok.json()["remaining_need"] == 0


def test_update_needs_a_change_and_organizer(client):
    req = create(client)
    assert patch(client, req["request_id"], {"expected_version": 1}).status_code == 422
    res = patch(client, req["request_id"], {"expected_version": 1, "priority": "normal"}, actor="volunteer:v1")
    assert res.status_code == 403


def test_update_replay_returns_original_result(client, ddb):
    req = create(client)
    key = str(uuid.uuid4())
    first = patch(client, req["request_id"], {"expected_version": 1, "requested_qty": 70}, key=key)
    again = patch(client, req["request_id"], {"expected_version": 1, "requested_qty": 70}, key=key)
    assert again.status_code == 200
    assert again.json() == first.json()
    assert again.headers.get("Idempotent-Replayed") == "true"
    assert client.get(f"/api/v1/requests/{req['request_id']}").json()["version"] == 2
