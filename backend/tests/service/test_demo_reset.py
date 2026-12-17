"""Demo reset: protected, wipes everything, seeds a consistent scenario."""

import pytest
from fastapi.testclient import TestClient

from tests.conftest import assert_invariants, count_items, headers
from tests.service.test_allocations import approve, plan

KEY = "correct-horse-battery"


@pytest.fixture
def keyed_client(ddb, monkeypatch):
    from app.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("DEMO_RESET_KEY", KEY)
    get_settings.cache_clear()
    yield TestClient(create_app())
    get_settings.cache_clear()


def reset(client, key=KEY, scenario="winter-night"):
    return client.post("/api/v1/admin/reset", json={"scenario": scenario}, headers={"X-Demo-Key": key} if key else {})


def test_reset_disabled_without_configured_key(client):
    res = reset(client)
    assert (res.status_code, res.json()["error"]["code"]) == (403, "RESET_DISABLED")


def test_reset_rejects_wrong_or_missing_key(keyed_client, ddb):
    assert reset(keyed_client, key="nope-nope-nope").json()["error"]["code"] == "BAD_DEMO_KEY"
    assert reset(keyed_client, key=None).json()["error"]["code"] == "BAD_DEMO_KEY"
    assert count_items(ddb, "operations") == 0


def test_reset_wipes_everything_and_seeds_the_winter_night(keyed_client, ddb):
    # Create some mess first: a lot, a request, an approval with a task.
    keyed_client.post("/api/v1/donations/confirm", headers=headers(),
                      json={"rows": [{"collection_point": "central", "item_type": "jacket", "quantity": 3}]})
    keyed_client.post("/api/v1/requests", headers=headers(),
                      json={"shelter_id": "shelter-a", "item_type": "jacket", "requested_qty": 3, "priority": "high"})
    assert approve(keyed_client, plan(keyed_client)["lines"][0]).status_code == 201

    res = reset(keyed_client)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["deleted"] == {"tasks": 1, "requests": 1, "inventory": 1, "operations": 3}
    assert body["seeded"] == {"lots": 3, "requests": 4}
    assert count_items(ddb, "tasks") == 0
    assert count_items(ddb, "operations") == 1 + 4 + 1  # donation + 4 requests + the reset itself
    p = plan(keyed_client)
    assert p["by_item"]["blanket"] == {"available": 120, "needed": 150, "planned": 120, "unmet": 30}
    assert p["by_item"]["jacket"]["unmet"] == 0
    assert_invariants(ddb)


def test_reset_to_empty(keyed_client, ddb):
    reset(keyed_client)
    body = reset(keyed_client, scenario="empty").json()
    assert body["seeded"] == {"lots": 0, "requests": 0}
    assert (count_items(ddb, "inventory"), count_items(ddb, "requests"), count_items(ddb, "operations")) == (0, 0, 1)


def test_reset_rejects_unknown_scenario(keyed_client):
    assert reset(keyed_client, scenario="chaos").status_code == 422
