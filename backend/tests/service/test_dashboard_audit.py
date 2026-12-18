"""Dashboard aggregates and the audit trail (T11: committed changes have receipts)."""

from tests.conftest import assert_invariants, count_items, snapshot
from tests.service.test_allocations import approve, pdf_scenario, plan
from tests.service.test_task_lifecycle import V1, act


def test_dashboard_on_empty_workspace(client):
    d = client.get("/api/v1/dashboard").json()
    assert set(d["items"]) == {"blanket", "jacket", "sweater"}
    assert d["items"]["blanket"]["stock"]["available_qty"] == 0
    assert d["tasks_by_status"] == {"OPEN": 0, "CLAIMED": 0, "COLLECTED": 0, "DELIVERED": 0, "CANCELLED": 0}
    assert d["integrity_ok"] is True and d["recent_activity"] == []


def test_dashboard_tracks_the_whole_flow_and_writes_nothing(client, ddb):
    pdf_scenario(client)
    d = client.get("/api/v1/dashboard").json()
    b = d["items"]["blanket"]
    assert (b["stock"]["available_qty"], b["demand"]["remaining_need"], b["short_after_plan"]) == (120, 150, 30)
    assert b["demand"]["open_requests"] == 3

    task = approve(client, plan(client)["lines"][0]).json()["task"]  # A: 60
    task = act(client, task, "claim", V1).json()["task"]
    d = client.get("/api/v1/dashboard").json()
    b = d["items"]["blanket"]
    assert (b["stock"]["available_qty"], b["stock"]["reserved_qty"]) == (60, 60)
    assert (b["demand"]["remaining_need"], b["short_after_plan"]) == (90, 30)
    assert d["tasks_by_status"]["CLAIMED"] == 1 and d["units_in_transit"] == 60

    task = act(client, task, "collect", V1).json()["task"]
    act(client, task, "deliver", V1)
    before = (count_items(ddb, "operations"), snapshot(ddb))
    d = client.get("/api/v1/dashboard").json()
    b = d["items"]["blanket"]
    assert (b["stock"]["delivered_qty"], b["demand"]["delivered_qty"], d["units_in_transit"]) == (60, 60, 0)
    assert d["tasks_by_status"]["DELIVERED"] == 1 and d["integrity_ok"] is True
    assert d["recent_activity"][0]["action"] == "task.deliver"
    assert (count_items(ddb, "operations"), snapshot(ddb)) == before
    assert_invariants(ddb)


def test_audit_lists_every_committed_change_newest_first(client, ddb):
    lot, a, b, c = pdf_scenario(client)
    approve(client, plan(client)["lines"][0])
    page = client.get("/api/v1/audit").json()
    assert page["total"] == count_items(ddb, "operations") == 5  # donation, 3 requests, approval
    actions = [e["action"] for e in page["entries"]]
    assert actions[0] == "allocation.approve" and actions[-1] == "donation.confirm"
    times = [e["created_at"] for e in page["entries"]]
    assert times == sorted(times, reverse=True)
    top = page["entries"][0]
    assert top["actor"] == "organizer:demo" and top["actor_role"] == "organizer" and top["status_code"] == 201
    assert any(i.startswith("TASK-") for i in top["entity_ids"]) and "Approved 60 blanket" in top["summary"]
    assert set(page["actions"]) == {"donation.confirm", "request.create", "allocation.approve"}


def test_audit_filters_and_pagination(client):
    lot, a, b, c = pdf_scenario(client)
    assert client.get("/api/v1/audit", params={"action": "request.create"}).json()["total"] == 3
    assert client.get("/api/v1/audit", params={"entity_id": a["request_id"]}).json()["total"] == 1
    assert client.get("/api/v1/audit", params={"actor": "volunteer"}).json()["total"] == 0
    p1 = client.get("/api/v1/audit", params={"limit": 2}).json()
    p2 = client.get("/api/v1/audit", params={"limit": 2, "offset": 2}).json()
    assert len(p1["entries"]) == len(p2["entries"]) == 2
    assert {e["operation_id"] for e in p1["entries"]}.isdisjoint(e["operation_id"] for e in p2["entries"])
    assert client.get("/api/v1/audit", params={"limit": 500}).status_code == 422


def test_failed_changes_leave_no_audit_entry(client, ddb):
    pdf_scenario(client)
    before = client.get("/api/v1/audit").json()["total"]
    line = plan(client)["lines"][0]
    assert approve(client, line, quantity=999).status_code == 409
    assert client.get("/api/v1/audit").json()["total"] == before
