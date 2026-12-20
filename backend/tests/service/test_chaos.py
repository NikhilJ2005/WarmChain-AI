"""Model-based chaos test: random sequences of every operation by several actors.

After EVERY step: all balance invariants hold, and the API never answers 5xx.
Includes stale versions, wrong roles, invalid input, replays of earlier
requests (same key and payload, and same key with a different payload),
cancels, releases and redirects.
"""

import random
import uuid

import pytest

from app.domain.invariants import check_invariants
from tests.conftest import snapshot

ALLOWED = {200, 201, 403, 404, 409, 422}
ITEMS = ["blanket", "jacket", "sweater"]
POINTS = ["central", "north"]
SHELTERS = ["shelter-a", "shelter-b", "shelter-c"]
ACTORS = ["organizer:demo", "organizer:other", "volunteer:v1", "volunteer:v2", "volunteer:v3"]


class Chaos:
    def __init__(self, client, ddb, rnd):
        self.c, self.ddb, self.r = client, ddb, rnd
        self.sent = []  # (method, path, body, headers, status, json) for replays
        self.counts = {}

    def call(self, method, path, body=None, actor=None, key=None):
        headers = {}
        if actor:
            headers = {"X-Actor": actor, "Idempotency-Key": key or str(uuid.uuid4())}
        res = self.c.request(method, "/api/v1" + path, json=body, headers=headers)
        assert res.status_code in ALLOWED, (method, path, body, res.status_code, res.text)
        if actor and res.status_code in (200, 201):
            self.sent.append((method, path, body, headers, res.status_code, res.json()))
        self.counts[res.status_code] = self.counts.get(res.status_code, 0) + 1
        return res

    def actor(self, organizer_bias=0.6):
        return self.r.choice(ACTORS[:2]) if self.r.random() < organizer_bias else self.r.choice(ACTORS)

    def qty(self):
        # Mostly valid, sometimes invalid (0, negative, too big, fractional)
        return self.r.choice([self.r.randint(1, 60)] * 8 + [0, -3, 10_001, 2.5])

    # ---- operations -------------------------------------------------------
    def donate(self):
        rows = [{"collection_point": self.r.choice(POINTS + ["mars"] if self.r.random() < 0.05 else POINTS),
                 "item_type": self.r.choice(ITEMS), "quantity": self.qty()} for _ in range(self.r.randint(1, 3))]
        self.call("POST", "/donations/confirm", {"rows": rows}, self.actor())

    def request(self):
        self.call("POST", "/requests", {"shelter_id": self.r.choice(SHELTERS), "item_type": self.r.choice(ITEMS),
                                        "requested_qty": self.qty(), "priority": self.r.choice(["urgent", "high", "normal"])},
                  self.actor())

    def edit(self):
        reqs = self.c.get("/api/v1/requests").json()["requests"]
        if not reqs:
            return
        q = self.r.choice(reqs)
        version = q["version"] if self.r.random() < 0.75 else max(1, q["version"] - 1)
        new = self.r.choice([q["requested_qty"] + self.r.randint(-40, 40), q["reserved_qty"] + q["delivered_qty"]])
        self.call("PATCH", f"/requests/{q['request_id']}", {"expected_version": version, "requested_qty": max(1, new)}, self.actor())

    def approve(self):
        lines = self.c.post("/api/v1/plans").json()["lines"]
        if not lines:
            return
        l = self.r.choice(lines)
        body = {"lot_id": l["lot_id"], "request_id": l["request_id"], "quantity": l["quantity"],
                "expected_request_version": l["request_version"]}
        if self.r.random() < 0.15:
            body["quantity"] = l["quantity"] + self.r.randint(1, 50)  # tampered
        if self.r.random() < 0.1:
            body["expected_request_version"] = max(1, l["request_version"] - 1)  # stale
        self.call("POST", "/allocations/approve", body, self.actor())

    def task_action(self):
        tasks = [t for t in self.c.get("/api/v1/tasks").json()["tasks"] if t["status"] not in ("DELIVERED", "CANCELLED")] \
            or self.c.get("/api/v1/tasks").json()["tasks"]
        if not tasks:
            return
        t = self.r.choice(tasks)
        owner = f"volunteer:{t['volunteer_id']}" if t.get("volunteer_id") else None
        if self.r.random() < 0.7:  # the sensible next step, by the right person
            action, actor = {
                "OPEN": (self.r.choice(["claim", "claim", "cancel"]), None),
                "CLAIMED": (self.r.choice(["collect", "collect", "release", "cancel", "redirect"]), owner),
                "COLLECTED": (self.r.choice(["deliver", "deliver", "redirect"]), owner),
            }.get(t["status"], ("claim", None))
            if action == "claim":
                actor = self.r.choice(ACTORS[2:])
            if action in ("cancel", "redirect"):
                actor = self.r.choice(ACTORS[:2])
        else:  # chaos: any action, any actor
            action = self.r.choice(["claim", "release", "collect", "deliver", "cancel", "redirect"])
            actor = self.r.choice(ACTORS)
        body = {"expected_version": t["version"] if self.r.random() < 0.85 else max(1, t["version"] - 1)}
        if action == "redirect":
            reqs = self.c.get("/api/v1/requests").json()["requests"]
            same = [r for r in reqs if r["item_type"] == t["item_type"] and r["request_id"] != t["request_id"]]
            target = self.r.choice(same if same and self.r.random() < 0.8 else reqs)
            body |= {"new_request_id": target["request_id"], "expected_new_request_version": target["version"]}
        self.call("POST", f"/tasks/{t['task_id']}/{action}", body, actor or self.r.choice(ACTORS))

    def replay(self):
        if not self.sent:
            return
        method, path, body, headers, status, first = self.r.choice(self.sent)
        if self.r.random() < 0.7:  # exact replay: same result, never re-applied
            res = self.c.request(method, "/api/v1" + path, json=body, headers=headers)
            assert res.status_code == status and res.json() == first
            assert res.headers.get("Idempotent-Replayed") == "true"
        else:  # same key, different payload
            altered = {**(body or {}), "_tamper": 1}
            res = self.c.request(method, "/api/v1" + path, json=altered, headers=headers)
            assert res.status_code in (409, 422), res.text

    def step(self):
        op = self.r.choices(
            [self.donate, self.request, self.edit, self.approve, self.task_action, self.replay],
            weights=[2, 2, 2, 4, 7, 2],
        )[0]
        op()
        s = snapshot(self.ddb)
        problems = check_invariants(s["inventory"], s["requests"], s["tasks"])
        assert problems == [], (op.__name__, problems)


@pytest.mark.parametrize("seed", range(12))
def test_random_operation_sequences_keep_every_invariant(client, ddb, seed):
    chaos = Chaos(client, ddb, random.Random(seed))
    for _ in range(120):
        chaos.step()
    assert client.get("/api/v1/integrity").json()["ok"] is True
    # The sequence must actually exercise success and conflict paths, not just rejections.
    assert chaos.counts.get(201, 0) > 5 and chaos.counts.get(200, 0) > 5 and chaos.counts.get(409, 0) > 0, chaos.counts
