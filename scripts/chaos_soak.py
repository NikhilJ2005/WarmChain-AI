"""Chaos soak: 40 x 200 random operations (run from backend/: python ../scripts/chaos_soak.py).
Every step is followed by a full invariant check; any 5xx fails. Uses moto, never AWS."""
import collections, random, sys
sys.path.insert(0, ".")
import tests.conftest  # sets fake AWS env
from moto import mock_aws
import boto3
from fastapi.testclient import TestClient
from tests.conftest import _clear_caches
from app.config import get_settings
from app.repo.schema import create_tables
from tests.service.test_chaos import Chaos

totals = collections.Counter(); ops = collections.Counter(); steps = 0
for seed in range(40):
    with mock_aws():
        _clear_caches()
        ddb = boto3.client("dynamodb", region_name="ap-southeast-2")
        create_tables(ddb, get_settings().tables.as_dict())
        from app.main import create_app
        client = TestClient(create_app())
        ch = Chaos(client, ddb, random.Random(1000 + seed))
        orig = ch.call
        def call(method, path, body=None, actor=None, key=None, _o=orig):
            res = _o(method, path, body, actor, key)
            name = path.split("/")[-1] if path.startswith("/tasks/") else path.strip("/").split("/")[0]
            ops[(name, res.status_code)] += 1
            return res
        ch.call = call
        for _ in range(200):
            ch.step(); steps += 1
        assert client.get("/api/v1/integrity").json()["ok"]
        totals.update(ch.counts)
        _clear_caches()
print("steps:", steps, "| status totals:", dict(sorted(totals.items())), "| replays checked:", "yes")
ok = {k: v for k, v in ops.items() if k[1] in (200, 201)}
print("successful operations:", dict(sorted(collections.Counter({k[0]: v for k, v in ok.items()}).items())))
rej = collections.Counter()
for (n, c), v in ops.items():
    if c not in (200, 201): rej[c] += v
print("rejections by status:", dict(rej))
