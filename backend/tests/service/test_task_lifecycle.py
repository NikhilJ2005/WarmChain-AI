"""T05 claim conflicts, T07 state transitions, T08 cancel, release, redirect, integrity."""

import uuid

from tests.conftest import assert_invariants, count_items, headers
from tests.service.test_allocations import add_request, approve, donate, pdf_scenario, plan

V1, V2, ORG = "volunteer:v1", "volunteer:v2", "organizer:demo"


def act(client, task, action, actor, key=None, **extra):
    body = {"expected_version": task["version"], **extra}
    return client.post(f"/api/v1/tasks/{task['task_id']}/{action}", json=body, headers=headers(actor=actor, key=key))


def get_task(client, task_id):
    return client.get(f"/api/v1/tasks/{task_id}").json()


def open_task(client, line_index=0):
    """PDF scenario, approve one line, return the OPEN task."""
    pdf_scenario(client)
    res = approve(client, plan(client)["lines"][line_index])
    assert res.status_code == 201
    return res.json()["task"]


def totals(client):
    return client.get("/api/v1/inventory").json()["totals_by_item"]["blanket"]


def test_full_lifecycle_moves_reserved_to_delivered(client, ddb):
    task = open_task(client)
    r = act(client, task, "claim", V1)
    assert r.status_code == 200 and r.json()["task"]["status"] == "CLAIMED" and r.json()["task"]["volunteer_id"] == "v1"
    task = r.json()["task"]
    assert totals(client)["reserved_qty"] == 60  # claiming does not touch stock
    task = act(client, task, "collect", V1).json()["task"]
    assert task["status"] == "COLLECTED"
    r = act(client, task, "deliver", V1)
    assert r.status_code == 200
    body = r.json()
    assert body["task"]["status"] == "DELIVERED"
    assert (body["lot"]["reserved_qty"], body["lot"]["delivered_qty"]) == (0, 60)
    assert (body["request"]["reserved_qty"], body["request"]["delivered_qty"], body["request"]["remaining_need"]) == (0, 60, 0)
    t = totals(client)
    assert (t["available_qty"], t["reserved_qty"], t["delivered_qty"], t["accepted_qty"]) == (60, 0, 60, 120)
    assert_invariants(ddb)
    report = client.get("/api/v1/integrity").json()
    assert report["ok"] is True and report["tasks_by_status"] == {"DELIVERED": 1}


def test_second_claim_loses_and_owner_is_unchanged(client, ddb):
    task = open_task(client)
    assert act(client, task, "claim", V1).status_code == 200
    late = act(client, task, "claim", V2)  # same stale snapshot (version 1)
    assert late.status_code == 409
    assert late.json()["error"]["code"] == "TASK_ALREADY_CLAIMED"
    assert get_task(client, task["task_id"])["volunteer_id"] == "v1"
    assert_invariants(ddb)


def test_claim_replay_is_idempotent(client, ddb):
    task = open_task(client)
    key = str(uuid.uuid4())
    first = act(client, task, "claim", V1, key=key)
    again = act(client, task, "claim", V1, key=key)
    assert again.status_code == 200 and again.json() == first.json()
    assert again.headers.get("Idempotent-Replayed") == "true"


def test_roles_on_transitions(client, ddb):
    task = open_task(client)
    assert act(client, task, "claim", ORG).json()["error"]["code"] == "VOLUNTEER_ONLY"
    assert act(client, task, "cancel", V1).json()["error"]["code"] == "ORGANIZER_ONLY"
    task = act(client, task, "claim", V1).json()["task"]
    assert act(client, task, "collect", V2).json()["error"]["code"] == "NOT_ASSIGNEE"
    assert act(client, task, "collect", ORG).status_code == 200  # organizer may act for a volunteer


def test_invalid_transitions_are_rejected(client, ddb):
    """T07: cannot deliver from OPEN, claim a delivered task, cancel a collected one, or deliver twice."""
    task = open_task(client)
    assert act(client, task, "deliver", V1).json()["error"]["code"] == "INVALID_TRANSITION"
    assert act(client, task, "collect", V1).json()["error"]["code"] == "INVALID_TRANSITION"
    task = act(client, task, "claim", V1).json()["task"]
    task = act(client, task, "collect", V1).json()["task"]
    assert act(client, task, "cancel", ORG).json()["error"]["code"] == "ALREADY_COLLECTED"
    delivered = act(client, task, "deliver", V1).json()["task"]
    assert act(client, delivered, "deliver", V1).json()["error"]["code"] == "INVALID_TRANSITION"
    assert act(client, delivered, "claim", V2).json()["error"]["code"] == "TASK_ALREADY_CLAIMED"
    assert totals(client)["delivered_qty"] == 60  # delivered exactly once
    assert_invariants(ddb)


def test_stale_task_version_is_rejected(client, ddb):
    task = open_task(client)
    claimed = act(client, task, "claim", V1).json()["task"]
    stale = {**claimed, "version": 1}
    assert act(client, stale, "collect", V1).json()["error"]["code"] == "STALE_VERSION"


def test_cancel_before_pickup_restores_stock_exactly_once(client, ddb):
    """T08: reservation restored once; request outstanding again; cancelled task cannot be claimed."""
    task = open_task(client)
    key = str(uuid.uuid4())
    r = act(client, task, "cancel", ORG, key=key, reason="shelter closed tonight")
    assert r.status_code == 200
    assert act(client, task, "cancel", ORG, key=key, reason="shelter closed tonight").headers.get("Idempotent-Replayed") == "true"
    t = totals(client)
    assert (t["available_qty"], t["reserved_qty"]) == (120, 0)
    assert r.json()["request"]["remaining_need"] == 60
    cancelled = r.json()["task"]
    assert cancelled["status"] == "CANCELLED"
    assert act(client, cancelled, "claim", V1).json()["error"]["code"] == "TASK_ALREADY_CLAIMED"
    assert [l["shelter_id"] for l in plan(client)["lines"]][0] == "shelter-a"  # replanned
    assert_invariants(ddb)


def test_cancel_claimed_task(client, ddb):
    task = open_task(client)
    claimed = act(client, task, "claim", V1).json()["task"]
    assert act(client, claimed, "cancel", ORG).status_code == 200
    assert totals(client)["reserved_qty"] == 0
    assert_invariants(ddb)


def test_release_own_claim_reopens_task(client, ddb):
    task = open_task(client)
    claimed = act(client, task, "claim", V1).json()["task"]
    assert act(client, claimed, "release", V2).json()["error"]["code"] == "NOT_ASSIGNEE"
    r = act(client, claimed, "release", V1)
    assert r.status_code == 200
    reopened = r.json()["task"]
    assert reopened["status"] == "OPEN" and reopened.get("volunteer_id") is None
    assert totals(client)["reserved_qty"] == 60  # still reserved for the shelter
    assert act(client, reopened, "claim", V2).json()["task"]["volunteer_id"] == "v2"
    assert client.get("/api/v1/tasks", params={"status": "CLAIMED"}).json()["tasks"][0]["volunteer_id"] == "v2"
    assert_invariants(ddb)


def test_redirect_in_flight_task_when_need_drops_mid_route(client, ddb):
    """Shelter B's need drops while its 40 blankets are in a car: redirect them to C, then reduce B."""
    _, a, b, c = pdf_scenario(client)
    p = plan(client)
    line_b = next(l for l in p["lines"] if l["shelter_id"] == "shelter-b")
    task = approve(client, line_b).json()["task"]
    task = act(client, task, "claim", V1).json()["task"]
    task = act(client, task, "collect", V1).json()["task"]

    b_now = client.get(f"/api/v1/requests/{b['request_id']}").json()
    blocked = client.patch(f"/api/v1/requests/{b['request_id']}", json={"expected_version": b_now["version"], "requested_qty": 10}, headers=headers())
    assert blocked.json()["error"]["code"] == "DEMAND_BELOW_COMMITTED"

    c_now = client.get(f"/api/v1/requests/{c['request_id']}").json()
    r = act(client, task, "redirect", ORG, new_request_id=c["request_id"], expected_new_request_version=c_now["version"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["task"]["shelter_id"] == "shelter-c" and body["task"]["status"] == "COLLECTED"
    assert (body["previous_request"]["reserved_qty"], body["request"]["reserved_qty"]) == (0, 40)
    assert_invariants(ddb)

    b_now = client.get(f"/api/v1/requests/{b['request_id']}").json()
    ok = client.patch(f"/api/v1/requests/{b['request_id']}", json={"expected_version": b_now["version"], "requested_qty": 10}, headers=headers())
    assert ok.status_code == 200

    delivered = act(client, body["task"], "deliver", V1).json()
    assert delivered["request"]["request_id"] == c["request_id"] and delivered["request"]["delivered_qty"] == 40
    assert_invariants(ddb)


def test_redirect_guards(client, ddb):
    _, a, b, c = pdf_scenario(client)
    jackets = add_request(client, "shelter-b", 100, "high", item="jacket")
    task = approve(client, plan(client)["lines"][0]).json()["task"]  # A: 60
    assert act(client, task, "redirect", ORG, new_request_id=c["request_id"], expected_new_request_version=1).json()["error"]["code"] == "INVALID_TRANSITION"
    task = act(client, task, "claim", V1).json()["task"]
    def redirect(target, version=1, actor=ORG):
        return act(client, task, "redirect", actor, new_request_id=target, expected_new_request_version=version).json()["error"]["code"]
    assert redirect(c["request_id"]) == "EXCEEDS_NEED"  # C needs 50 < 60
    assert redirect(jackets["request_id"]) == "ITEM_MISMATCH"
    assert redirect(a["request_id"]) == "SAME_REQUEST"
    assert redirect(b["request_id"], version=9) == "STALE_VERSION"
    assert redirect(b["request_id"], actor=V1) == "ORGANIZER_ONLY"
    assert count_items(ddb, "tasks") == 1
    assert_invariants(ddb)


def test_integrity_endpoint_reports_a_corrupted_balance(client, ddb):
    open_task(client)
    assert client.get("/api/v1/integrity").json()["ok"] is True
    lot_id = client.get("/api/v1/inventory").json()["lots"][0]["lot_id"]
    ddb.update_item(TableName="warmchain-test-inventory", Key={"lot_id": {"S": lot_id}},
                    UpdateExpression="SET available_qty = :x", ExpressionAttributeValues={":x": {"N": "999"}})
    report = client.get("/api/v1/integrity").json()
    assert report["ok"] is False and any("accepted" in v for v in report["violations"])
