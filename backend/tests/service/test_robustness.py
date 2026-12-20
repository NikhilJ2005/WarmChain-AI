"""Failure paths: transient AWS errors, unexpected errors, catalog, plan filters, AI stop reasons."""

import json

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from fastapi.testclient import TestClient

from app.ai.extractor import AIUnavailable
from tests.conftest import count_items, headers
from tests.service.test_allocations import add_request, donate


def _throttle(*a, **k):
    raise ClientError({"Error": {"Code": "ThrottlingException", "Message": "Rate exceeded"}}, "Op")


def test_transient_dynamodb_errors_become_503_not_500(ddb, monkeypatch):
    from app.main import create_app
    from app.repo import dynamo

    client = TestClient(create_app(), raise_server_exceptions=False)
    real = dynamo.dynamodb_client()
    monkeypatch.setattr(real, "scan", _throttle)
    res = client.get("/api/v1/inventory")
    assert (res.status_code, res.json()["error"]["code"]) == (503, "SERVICE_UNAVAILABLE")
    assert client.get("/api/v1/dashboard").status_code == 503


def test_throttled_transaction_is_503_and_writes_nothing(ddb, monkeypatch):
    from app.main import create_app
    from app.repo import dynamo

    client = TestClient(create_app(), raise_server_exceptions=False)
    monkeypatch.setattr(dynamo.dynamodb_client(), "transact_write_items", _throttle)
    res = client.post("/api/v1/donations/confirm", headers=headers(),
                      json={"rows": [{"collection_point": "central", "item_type": "blanket", "quantity": 5}]})
    assert res.status_code == 503 and res.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert count_items(ddb, "inventory") == 0 and count_items(ddb, "operations") == 0


def test_network_failure_reaching_dynamodb_is_503(ddb, monkeypatch):
    from app.main import create_app
    from app.repo import dynamo

    def down(*a, **k):
        raise EndpointConnectionError(endpoint_url="https://dynamodb.example")

    monkeypatch.setattr(dynamo.dynamodb_client(), "get_item", down)
    client = TestClient(create_app(), raise_server_exceptions=False)
    res = client.get("/api/v1/requests/REQ-0000000000")
    assert (res.status_code, res.json()["error"]["code"]) == (503, "SERVICE_UNAVAILABLE")


def test_unexpected_error_uses_the_envelope_and_hides_internals(ddb, monkeypatch):
    from app.main import create_app
    from app.services import inventory

    def boom(*a, **k):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(inventory, "list_lots", boom)
    res = TestClient(create_app(), raise_server_exceptions=False).get("/api/v1/inventory")
    assert res.status_code == 500
    assert res.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret" not in res.text


def test_catalog_lists_the_closed_vocabulary(client):
    c = client.get("/api/v1/catalog").json()
    assert c["item_types"] == ["blanket", "jacket", "sweater"]
    assert set(c["collection_points"]) == {"central", "north"} and len(c["shelters"]) == 3


def test_plan_item_filter_and_volunteer_task_filter(client):
    donate(client, 10)
    donate(client, 5, item="jacket", point="north")
    add_request(client, "shelter-a", 10, "urgent")
    add_request(client, "shelter-b", 5, "high", item="jacket")
    p = client.post("/api/v1/plans", json={"item_type": "jacket"}).json()
    assert [l["item_type"] for l in p["lines"]] == ["jacket"] and set(p["by_item"]) == {"jacket"}
    assert client.get("/api/v1/tasks", params={"volunteer_id": "nobody"}).json()["tasks"] == []


def test_corrupt_stored_balances_refuse_planning(client, ddb):
    lot = donate(client, 10)
    ddb.update_item(TableName="warmchain-test-inventory", Key={"lot_id": {"S": lot["lot_id"]}},
                    UpdateExpression="SET available_qty = :x", ExpressionAttributeValues={":x": {"N": "-3"}})
    res = client.post("/api/v1/plans")
    assert res.status_code == 503 and res.json()["error"]["code"] == "INVALID_SNAPSHOT"


class _Resp:
    def __init__(self, stop, content):
        self.stop_reason, self.content = stop, content


def _txt(t):
    return type("B", (), {"type": "text", "text": t})()


@pytest.mark.parametrize("resp,needle", [
    (_Resp("refusal", []), "declined"),
    (_Resp("max_tokens", [_txt("{")]), "cut off"),
    (_Resp("end_turn", []), "no answer"),
], ids=["refusal", "max-tokens", "empty"])
def test_claude_stop_reasons_become_ai_unavailable(monkeypatch, resp, needle):
    from app.ai import extractor
    from app.config import get_settings

    monkeypatch.setenv("BEDROCK_MODEL_ID", "global.anthropic.claude-haiku-5-5")
    get_settings.cache_clear()
    monkeypatch.setattr(extractor, "_call", lambda *a, **k: resp)
    with pytest.raises(AIUnavailable) as exc:
        extractor.bedrock_extract("35 blankets")
    assert needle in str(exc.value)
    get_settings.cache_clear()


def test_claude_success_path(monkeypatch):
    from app.ai import extractor
    from app.config import get_settings

    monkeypatch.setenv("BEDROCK_MODEL_ID", "global.anthropic.claude-haiku-5-5")
    get_settings.cache_clear()
    body = {"rows": [{"item_type": "sweater", "quantity": 18, "collection_point": "central"}], "warnings": [], "unsupported_items": []}
    monkeypatch.setattr(extractor, "_call", lambda *a, **k: _Resp("end_turn", [_txt(json.dumps(body))]))
    draft = extractor.parse_donation_text("Central got 18 sweaters")
    assert [(r.item_type.value, r.quantity) for r in draft.rows] == [("sweater", 18)]
    get_settings.cache_clear()
