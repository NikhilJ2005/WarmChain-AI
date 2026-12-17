from fastapi.testclient import TestClient


def test_health_ok_when_all_tables_active(client):
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"]["ok"] is True
    assert body["database"]["endpoint"] == "aws"
    assert set(body["database"]["tables"]) == {"inventory", "requests", "tasks", "operations"}
    assert all(t["status"] == "ACTIVE" for t in body["database"]["tables"].values())
    # The model is never called by health, and the response says so.
    assert body["ai"]["checked"] is False


def test_health_degraded_and_503_when_a_table_is_missing(ddb):
    ddb.delete_table(TableName="warmchain-test-operations")
    from app.main import create_app

    res = TestClient(create_app()).get("/api/v1/health")
    assert res.status_code == 503
    body = res.json()
    assert body["status"] == "degraded"
    assert body["database"]["tables"]["operations"]["status"] == "MISSING"
    assert body["database"]["tables"]["inventory"]["status"] == "ACTIVE"


def test_unknown_route_uses_error_envelope(client):
    res = client.get("/api/v1/nope")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "NOT_FOUND"
