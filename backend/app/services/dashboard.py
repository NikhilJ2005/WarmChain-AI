"""Dashboard: one read that aggregates real records. No separately stored
counters exist that could drift from the lots, requests and tasks."""

from __future__ import annotations

from collections import Counter

from app.domain.allocator import LotSnapshot, RequestSnapshot, plan_allocations
from app.domain.catalog import ItemType
from app.domain.invariants import check_invariants
from app.repo.dynamo import Store
from app.schemas import DashboardView, DemandTotals, ItemOverview, StockTotals
from app.services.audit import all_entries
from app.services.operations import now_iso

TASK_STATUSES = ("OPEN", "CLAIMED", "COLLECTED", "DELIVERED", "CANCELLED")


def dashboard(store: Store) -> DashboardView:
    lots = store.scan_all("inventory")
    reqs = store.scan_all("requests")
    tasks = store.scan_all("tasks")
    violations = check_invariants(lots, reqs, tasks)

    plan = None
    if not violations:
        plan = plan_allocations(
            [LotSnapshot(l["lot_id"], l["item_type"], l["collection_point"], l["available_qty"], l["created_at"], l["version"]) for l in lots],
            [RequestSnapshot(r["request_id"], r["shelter_id"], r["item_type"], r["requested_qty"], r["reserved_qty"],
                             r["delivered_qty"], r["priority"], r["created_at"], r["version"], r.get("preferred_point"))
             for r in reqs],
        )

    items: dict[str, ItemOverview] = {}
    for item in (i.value for i in ItemType):
        stock = StockTotals()
        for l in (l for l in lots if l["item_type"] == item):
            stock.accepted_qty += l["accepted_qty"]
            stock.available_qty += l["available_qty"]
            stock.reserved_qty += l["reserved_qty"]
            stock.delivered_qty += l["delivered_qty"]
        demand = DemandTotals()
        for r in (r for r in reqs if r["item_type"] == item):
            remaining = r["requested_qty"] - r["reserved_qty"] - r["delivered_qty"]
            demand.requested_qty += r["requested_qty"]
            demand.reserved_qty += r["reserved_qty"]
            demand.delivered_qty += r["delivered_qty"]
            demand.remaining_need += remaining
            demand.open_requests += remaining > 0
        short = plan.by_item[item].unmet if plan and item in plan.by_item else 0
        items[item] = ItemOverview(stock=stock, demand=demand, short_after_plan=short)

    counts = Counter(t["status"] for t in tasks)
    return DashboardView(
        items=items,
        tasks_by_status={s: counts.get(s, 0) for s in TASK_STATUSES},
        units_in_transit=sum(t["quantity"] for t in tasks if t["status"] in {"CLAIMED", "COLLECTED"}),
        integrity_ok=not violations,
        integrity_violations=violations,
        recent_activity=all_entries(store)[:8],
        generated_at=now_iso(),
    )



