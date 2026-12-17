"""Smoke test a deployed WarmChain API. Standard library only.

    python scripts/smoke_live.py https://<api-id>.execute-api.ap-southeast-2.amazonaws.com/api/v1

Writes a small amount of synthetic data (one 1-unit sweater lot tagged
"smoke-test" and one 1-unit request), so run it on the dev stack only.
Exits non-zero on the first failed check.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
import uuid

ORG = "organizer:smoke"


def call(base: str, method: str, path: str, body=None, actor=None, key=None):
    headers = {"Content-Type": "application/json"}
    if actor:
        headers["X-Actor"] = actor
    if key:
        headers["Idempotency-Key"] = key
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            status, raw, hdrs = res.status, res.read(), res.headers
    except urllib.error.HTTPError as err:
        status, raw, hdrs = err.code, err.read(), err.headers
    ms = (time.perf_counter() - start) * 1000
    return status, (json.loads(raw) if raw else None), hdrs, ms


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + detail) if detail else ''}")
    if not ok:
        sys.exit(1)


def main(base: str) -> None:
    base = base.rstrip("/")
    s, body, _, ms = call(base, "GET", "/health")
    check("health ok on AWS", s == 200 and body["database"]["endpoint"] == "aws", f"{ms:.0f} ms")

    s, body, _, _ = call(base, "GET", "/catalog")
    check("catalog served", s == 200 and "sweater" in body["item_types"])

    before = call(base, "GET", "/inventory")[1]["totals_by_item"].get("sweater", {}).get("accepted_qty", 0)

    bad = {"rows": [{"collection_point": "central", "item_type": "sweater", "quantity": 1.5}]}
    s, body, _, _ = call(base, "POST", "/donations/confirm", bad, ORG, str(uuid.uuid4()))
    check("fractional quantity rejected (422)", s == 422 and body["error"]["code"] == "VALIDATION_ERROR")

    s, body, _, _ = call(base, "POST", "/donations/confirm", bad | {"rows": [{**bad["rows"][0], "quantity": 1}]},
                         "volunteer:smoke", str(uuid.uuid4()))
    check("volunteer cannot record donations (403)", s == 403)

    key = str(uuid.uuid4())
    good = {"rows": [{"collection_point": "central", "item_type": "sweater", "quantity": 1, "source_ref": "smoke-test"}]}
    s1, b1, h1, ms = call(base, "POST", "/donations/confirm", good, ORG, key)
    check("donation committed (201)", s1 == 201 and len(b1["lots"]) == 1, f"{ms:.0f} ms")
    s2, b2, h2, _ = call(base, "POST", "/donations/confirm", good, ORG, key)
    check("same key replayed, not reapplied", s2 == 201 and b2 == b1 and h2.get("Idempotent-Replayed") == "true")
    s3, b3, _, _ = call(base, "POST", "/donations/confirm", {"rows": [{**good["rows"][0], "quantity": 2}]}, ORG, key)
    check("same key + different payload is 409", s3 == 409 and b3["error"]["code"] == "IDEMPOTENCY_KEY_REUSED")

    after = call(base, "GET", "/inventory")[1]["totals_by_item"]["sweater"]["accepted_qty"]
    check("stock grew by exactly 1 across 3 attempts", after - before == 1, f"{before} -> {after}")

    req = {"shelter_id": "shelter-c", "item_type": "sweater", "requested_qty": 1, "priority": "normal"}
    s, r, _, _ = call(base, "POST", "/requests", req, ORG, str(uuid.uuid4()))
    check("request created (201)", s == 201 and r["version"] == 1)
    rid = r["request_id"]
    s, r2, _, _ = call(base, "PATCH", f"/requests/{rid}", {"expected_version": 1, "requested_qty": 2}, ORG, str(uuid.uuid4()))
    check("versioned edit applied (v2)", s == 200 and r2["version"] == 2 and r2["requested_qty"] == 2)
    s, r3, _, _ = call(base, "PATCH", f"/requests/{rid}", {"expected_version": 1, "requested_qty": 3}, ORG, str(uuid.uuid4()))
    check("stale edit rejected (409 STALE_VERSION)", s == 409 and r3["error"]["code"] == "STALE_VERSION")
    final = call(base, "GET", f"/requests/{rid}")[1]
    check("stale edit wrote nothing", final["requested_qty"] == 2 and final["version"] == 2)
    print("\nAll smoke checks passed.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
