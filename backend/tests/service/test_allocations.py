"""Planning (no writes) and atomic approval: T02 via the API, T03, T04, T09 (stale plan)."""

import uuid

from tests.conftest import assert_invariants, count_items, headers, snapshot


def donate(client, qty, item="blanket", point="central"):
    res = client.post("/api/v1/donations/confirm",
                      json={"rows": [{"collection_point": point, "item_type": item, "quantity": qty}]}, headers=headers())
    assert res.status_code == 201
    return res.json()["lots"][0]


def add_request(client, shelter, qty, priority, item="blanket", preferred=None):
    body = {"shelter_id": shelter, "item_type": item, "requested_qty": qty, "priority": priority}
    if preferred:
        body["preferred_point"] = preferred
    res = client.post("/api/v1/requests", json=body, headers=headers())
    assert res.status_code == 201
    return res.json()


def pdf_scenario(client):
    lot = donate(client, 120)
    c = add_request(client, "shelter-c", 50, "normal")
    b = add_request(client, "shelter-b", 40, "high")
    a = add_request(client, "shelter-a", 60, "urgent")
    return lot, a, b, c


def plan(client):
    res = client.post("/api/v1/plans")
    assert res.status_code == 200
    return res.json()


def approve(client, line, key=None, actor="organizer:demo", **override):
    body = {
        "lot_id": line["lot_id"],
        "request_id": line["request_id"],
        "quantity": line["quantity"],
        "expected_request_version": line["request_version"],
        **override,
    }
    return client.post("/api/v1/allocations/approve", json=body, headers=headers(actor=actor, key=key))


def test_plan_matches_pdf_and_writes_nothing(client, ddb):
    _, a, b, c = pdf_scenario(client)
    before = (count_items(ddb, "operations"), snapshot(ddb))
    p = plan(client)
    assert [(l["shelter_id"], l["quantity"]) for l in p["lines"]] == [("shelter-a", 60), ("shelter-b", 40), ("shelter-c", 20)]
    assert [(s["shelter_id"], s["unmet_qty"]) for s in p["shortages"]] == [("shelter-c", 30)]
    assert (p["planned_units"], p["unmet_units"]) == (120, 30)
    assert p["by_item"]["blanket"] == {"available": 120, "needed": 150, "planned": 120, "unmet": 30}
    assert (count_items(ddb, "operations"), snapshot(ddb)) == before


def test_approve_moves_available_to_reserved_and_opens_one_task(client, ddb):
    lot, a, *_ = pdf_scenario(client)
    line = plan(client)["lines"][0]
    res = approve(client, line)
    assert res.status_code == 201, res.text
    body = res.json()
    assert (body["lot"]["available_qty"], body["lot"]["reserved_qty"], body["lot"]["delivered_qty"]) == (60, 60, 0)
    assert (body["request"]["reserved_qty"], body["request"]["remaining_need"], body["request"]["version"]) == (60, 0, 2)
    assert body["task"]["status"] == "OPEN" and body["task"]["quantity"] == 60
    tasks = client.get("/api/v1/tasks").json()["tasks"]
    assert len(tasks) == 1 and tasks[0]["task_id"] == body["task"]["task_id"]
    assert client.get("/api/v1/tasks", params={"status": "OPEN"}).json()["tasks"] == tasks
    assert client.get("/api/v1/tasks", params={"status": "CLAIMED"}).json()["tasks"] == []
    inv = client.get("/api/v1/inventory").json()["totals_by_item"]["blanket"]
    assert (inv["available_qty"], inv["reserved_qty"]) == (60, 60)
    assert_invariants(ddb)

    after = plan(client)  # A is covered now; B and C still planned against the remaining 60
    assert [(l["shelter_id"], l["quantity"]) for l in after["lines"]] == [("shelter-b", 40), ("shelter-c", 20)]
    assert after["unmet_units"] == 30


def test_approve_replay_does_not_double_reserve(client, ddb):
    pdf_scenario(client)
    line = plan(client)["lines"][0]
    key = str(uuid.uuid4())
    first = approve(client, line, key=key)
    again = approve(client, line, key=key)
    assert again.status_code == 201 and again.json() == first.json()
    assert again.headers.get("Idempotent-Replayed") == "true"
    assert count_items(ddb, "tasks") == 1
    assert client.get("/api/v1/inventory").json()["totals_by_item"]["blanket"]["reserved_qty"] == 60
    assert_invariants(ddb)


def test_stale_plan_after_demand_edit_is_rejected(client, ddb):
    _, a, b, c = pdf_scenario(client)
    old = plan(client)
    line_c = old["lines"][2]
    edit = client.patch(f"/api/v1/requests/{c['request_id']}", json={"expected_version": 1, "requested_qty": 70}, headers=headers())
    assert edit.status_code == 200
    res = approve(client, line_c)
    assert res.status_code == 409 and res.json()["error"]["code"] == "STALE_PLAN"
    assert count_items(ddb, "tasks") == 0
    fresh = plan(client)
    assert [s["unmet_qty"] for s in fresh["shortages"]] == [50]  # C now needs 70, gets 20
    assert approve(client, fresh["lines"][2]).status_code == 201
    assert_invariants(ddb)


def test_two_approvals_competing_for_scarce_stock_never_over_reserve(client, ddb):
    """T04: both lines planned from the same snapshot; only what exists can be reserved."""
    donate(client, 50)
    add_request(client, "shelter-a", 50, "urgent")
    add_request(client, "shelter-b", 50, "high")
    p = plan(client)
    first = p["lines"][0]  # A takes all 50
    # A stale client approves B from the same lot as if the 50 were still there.
    forged = {**first, "request_id": p["shortages"][0]["request_id"], "request_version": 1}
    assert approve(client, first).status_code == 201
    res = approve(client, forged)
    assert res.status_code == 409 and res.json()["error"]["code"] == "INSUFFICIENT_STOCK"
    lot = client.get("/api/v1/inventory").json()["lots"][0]
    assert (lot["available_qty"], lot["reserved_qty"]) == (0, 50)
    assert count_items(ddb, "tasks") == 1
    assert_invariants(ddb)


def test_two_approvals_from_one_big_lot_both_succeed(client, ddb):
    """The lot guard is 'enough stock', not the lot version: no false conflicts."""
    pdf_scenario(client)
    p = plan(client)
    assert approve(client, p["lines"][0]).status_code == 201
    assert approve(client, p["lines"][1]).status_code == 201  # same lot, older lot version, still enough stock
    lot = client.get("/api/v1/inventory").json()["lots"][0]
    assert (lot["available_qty"], lot["reserved_qty"], lot["version"]) == (20, 100, 3)
    assert_invariants(ddb)


def test_approve_validation_and_guards(client, ddb):
    lot, a, *_ = pdf_scenario(client)
    line = plan(client)["lines"][0]
    assert approve(client, line, quantity=61).json()["error"]["code"] == "EXCEEDS_NEED"
    assert approve(client, line, quantity=0).status_code == 422
    assert approve(client, line, lot_id="LOT-0000000000").status_code == 404
    jackets = donate(client, 10, item="jacket")
    assert approve(client, line, lot_id=jackets["lot_id"], quantity=5).json()["error"]["code"] == "ITEM_MISMATCH"
    assert approve(client, line, actor="volunteer:v1").status_code == 403
    assert count_items(ddb, "tasks") == 0
    assert_invariants(ddb)


def test_insufficient_stock_message_when_lot_short(client, ddb):
    donate(client, 10)
    req = add_request(client, "shelter-a", 50, "urgent")
    line = plan(client)["lines"][0]
    res = approve(client, line, quantity=20)
    assert res.status_code == 409 and res.json()["error"]["code"] == "INSUFFICIENT_STOCK"
    assert res.json()["error"]["details"]["available_qty"] == 10
    assert req["remaining_need"] == 50
    assert_invariants(ddb)


def test_approve_all_by_replanning_covers_everything_coverable(client, ddb):
    """What the UI's 'Approve all' does: re-plan, approve the top line, repeat."""
    pdf_scenario(client)
    donate(client, 15, point="north")
    for _ in range(10):
        p = plan(client)
        if not p["lines"]:
            break
        assert approve(client, p["lines"][0]).status_code == 201
    final = plan(client)
    assert final["lines"] == [] and final["unmet_units"] == 15
    assert count_items(ddb, "tasks") == 4  # A, B, C from Central, C top-up from North
    assert_invariants(ddb)
