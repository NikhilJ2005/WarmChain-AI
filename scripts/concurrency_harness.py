"""Concurrency harness: prove claim and approval races against a running API.

    python scripts/concurrency_harness.py <ApiBaseUrl> [--trials 20] [--out docs/evidence/x.json]

For each trial it fires requests at the same instant (threads released by a
barrier) and checks the outcome against what was persisted:

  claim race     one OPEN task, two volunteers claim simultaneously
                 -> exactly one 200 and one 409; the stored owner is the winner
  approval race  one lot with 1 unit left, two requests approved simultaneously
                 -> exactly one 201; the lot ends with available 0, reserved 1

Finally GET /integrity must report zero invariant violations.

Writes synthetic data (tagged "harness"): per trial one 1-unit lot, plus a
1-unit task and two jacket requests in total. Use the dev stack only.
Standard library only; exits non-zero if any trial fails.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime

ORG = "organizer:harness"


def call(base, method, path, body=None, actor=None):
    headers = {"Content-Type": "application/json"}
    if actor:
        headers |= {"X-Actor": actor, "Idempotency-Key": str(uuid.uuid4())}
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method, headers=headers)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            status, raw = res.status, res.read()
    except urllib.error.HTTPError as err:
        status, raw = err.code, err.read()
    return status, (json.loads(raw) if raw else None), round((time.perf_counter() - t0) * 1000)


def must(status, body, expected, what):
    if status != expected:
        raise SystemExit(f"setup failed: {what}: HTTP {status} {body}")
    return body


def simultaneously(calls):
    """Run callables at the same instant; return their results in order."""
    barrier = threading.Barrier(len(calls))
    results = [None] * len(calls)
    started = [0.0] * len(calls)

    def worker(i, fn):
        barrier.wait()
        started[i] = time.perf_counter()
        results[i] = fn()

    threads = [threading.Thread(target=worker, args=(i, fn)) for i, fn in enumerate(calls)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results, round((max(started) - min(started)) * 1000, 2)


def donate_one(base, trial):
    body = {"rows": [{"collection_point": "north", "item_type": "jacket", "quantity": 1, "source_ref": f"harness {trial}"}]}
    return must(*call(base, "POST", "/donations/confirm", body, ORG)[:2], 201, "donation")["lots"][0]


def claim_race(base, request_id, trial):
    lot = donate_one(base, trial)
    req = must(*call(base, "GET", f"/requests/{request_id}")[:2], 200, "read request")
    appr = must(*call(base, "POST", "/allocations/approve", {
        "lot_id": lot["lot_id"], "request_id": request_id, "quantity": 1,
        "expected_request_version": req["version"]}, ORG)[:2], 201, "approve")
    task = appr["task"]
    vols = ["race-a", "race-b"] if trial % 2 == 0 else ["race-b", "race-a"]  # alternate who starts first
    (r1, r2), spread_ms = simultaneously([
        lambda v=v: call(base, "POST", f"/tasks/{task['task_id']}/claim", {"expected_version": task["version"]}, f"volunteer:{v}")
        for v in vols
    ])
    outcomes = {vols[0]: r1, vols[1]: r2}
    winners = [v for v, r in outcomes.items() if r[0] == 200]
    losers = [v for v, r in outcomes.items() if r[0] == 409]
    stored = must(*call(base, "GET", f"/tasks/{task['task_id']}")[:2], 200, "read task")
    ok = len(winners) == 1 and len(losers) == 1 and stored["status"] == "CLAIMED" and stored["volunteer_id"] == winners[0]
    return {
        "trial": trial, "task_id": task["task_id"], "ok": ok, "start_spread_ms": spread_ms,
        "results": {v: {"status": r[0], "code": (r[1] or {}).get("error", {}).get("code"), "ms": r[2]} for v, r in outcomes.items()},
        "winner": winners[0] if len(winners) == 1 else winners, "stored_owner": stored.get("volunteer_id"),
    }


def approval_race(base, request_ids, trial):
    lot = donate_one(base, trial)
    reqs = [must(*call(base, "GET", f"/requests/{rid}")[:2], 200, "read request") for rid in request_ids]
    (r1, r2), spread_ms = simultaneously([
        lambda r=r: call(base, "POST", "/allocations/approve", {
            "lot_id": lot["lot_id"], "request_id": r["request_id"], "quantity": 1,
            "expected_request_version": r["version"]}, ORG)
        for r in reqs
    ])
    lots = must(*call(base, "GET", "/inventory?item_type=jacket")[:2], 200, "inventory")["lots"]
    after = next(l for l in lots if l["lot_id"] == lot["lot_id"])
    statuses = sorted([r1[0], r2[0]])
    ok = statuses == [201, 409] and (after["available_qty"], after["reserved_qty"]) == (0, 1)
    return {
        "trial": trial, "lot_id": lot["lot_id"], "ok": ok, "start_spread_ms": spread_ms,
        "results": [{"status": r[0], "code": (r[1] or {}).get("error", {}).get("code"), "ms": r[2]} for r in (r1, r2)],
        "lot_after": {k: after[k] for k in ("available_qty", "reserved_qty", "delivered_qty", "accepted_qty")},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base_url")
    ap.add_argument("--trials", type=int, default=20)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    base = args.base_url.rstrip("/")

    health = must(*call(base, "GET", "/health")[:2], 200, "health")
    target = {"region": health["region"], "database_endpoint": health["database"]["endpoint"], "stage": health["stage"]}
    print(f"Target: {base}  ({target})")
    big = lambda shelter: must(*call(base, "POST", "/requests", {
        "shelter_id": shelter, "item_type": "jacket", "requested_qty": 10_000, "priority": "normal"}, ORG)[:2], 201, "request")
    req_b, req_c = big("shelter-b"), big("shelter-c")

    claims, approvals = [], []
    for i in range(args.trials):
        c = claim_race(base, req_b["request_id"], i)
        claims.append(c)
        a = approval_race(base, [req_b["request_id"], req_c["request_id"]], i)
        approvals.append(a)
        print(f"trial {i + 1:>2}: claim race {'PASS' if c['ok'] else 'FAIL'} (winner {c['winner']}, spread {c['start_spread_ms']} ms)"
              f" | approval race {'PASS' if a['ok'] else 'FAIL'} ({[r['status'] for r in a['results']]})")

    integrity = must(*call(base, "GET", "/integrity")[:2], 200, "integrity")
    summary = {
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "target": target,
        "trials": args.trials,
        "claim_race": {"passed": sum(c["ok"] for c in claims), "failed": sum(not c["ok"] for c in claims),
                       "winners": {v: sum(c["winner"] == v for c in claims) for v in ("race-a", "race-b")}},
        "approval_race": {"passed": sum(a["ok"] for a in approvals), "failed": sum(not a["ok"] for a in approvals),
                          "loser_codes": sorted({r["code"] for a in approvals for r in a["results"] if r["code"]})},
        "integrity": {"ok": integrity["ok"], "violations": integrity["violations"], "lots": integrity["lots"],
                      "requests": integrity["requests"], "tasks": integrity["tasks"]},
    }
    print(json.dumps(summary, indent=2))
    if args.out:
        with open(args.out, "w") as fh:
            json.dump({"summary": summary, "claim_trials": claims, "approval_trials": approvals}, fh, indent=2)
        print(f"Wrote {args.out}")
    all_ok = summary["claim_race"]["failed"] == 0 and summary["approval_race"]["failed"] == 0 and integrity["ok"]
    print("\nRESULT:", "ALL PASSED" if all_ok else "FAILURES FOUND")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
