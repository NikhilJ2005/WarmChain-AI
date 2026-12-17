"""Balance invariants that must hold after every committed write.

    lot:      accepted = available + reserved + delivered, all >= 0
    request:  requested - reserved - delivered >= 0, all >= 0
    tasks:    OPEN/CLAIMED/COLLECTED task units == reserved units (per lot and per request)
              DELIVERED task units == delivered units (per lot and per request)

Pure: used by tests after every scenario and by the dashboard's live
"balances check" badge.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

HOLDING_STATUSES = {"OPEN", "CLAIMED", "COLLECTED"}


def check_invariants(
    lots: Iterable[dict[str, Any]],
    requests: Iterable[dict[str, Any]],
    tasks: Iterable[dict[str, Any]],
) -> list[str]:
    """Return human-readable violations; an empty list means all balances reconcile."""
    lots, requests, tasks = list(lots), list(requests), list(tasks)
    problems: list[str] = []

    held_by_lot: dict[str, int] = defaultdict(int)
    held_by_req: dict[str, int] = defaultdict(int)
    done_by_lot: dict[str, int] = defaultdict(int)
    done_by_req: dict[str, int] = defaultdict(int)
    for t in tasks:
        if t["quantity"] <= 0:
            problems.append(f"task {t['task_id']}: non-positive quantity")
        if t["status"] in HOLDING_STATUSES:
            held_by_lot[t["lot_id"]] += t["quantity"]
            held_by_req[t["request_id"]] += t["quantity"]
        elif t["status"] == "DELIVERED":
            done_by_lot[t["lot_id"]] += t["quantity"]
            done_by_req[t["request_id"]] += t["quantity"]

    for lot in lots:
        lid = lot["lot_id"]
        a, r, d = lot["available_qty"], lot["reserved_qty"], lot["delivered_qty"]
        if min(a, r, d) < 0:
            problems.append(f"lot {lid}: negative quantity (available {a}, reserved {r}, delivered {d})")
        if lot["accepted_qty"] != a + r + d:
            problems.append(f"lot {lid}: accepted {lot['accepted_qty']} != available {a} + reserved {r} + delivered {d}")
        if held_by_lot[lid] != r:
            problems.append(f"lot {lid}: reserved {r} but open/claimed/collected tasks hold {held_by_lot[lid]}")
        if done_by_lot[lid] != d:
            problems.append(f"lot {lid}: delivered {d} but delivered tasks total {done_by_lot[lid]}")

    for req in requests:
        rid = req["request_id"]
        q, r, d = req["requested_qty"], req["reserved_qty"], req["delivered_qty"]
        if min(q, r, d) < 0 or q - r - d < 0:
            problems.append(f"request {rid}: impossible balances (requested {q}, reserved {r}, delivered {d})")
        if held_by_req[rid] != r:
            problems.append(f"request {rid}: reserved {r} but open/claimed/collected tasks hold {held_by_req[rid]}")
        if done_by_req[rid] != d:
            problems.append(f"request {rid}: delivered {d} but delivered tasks total {done_by_req[rid]}")
    return problems
