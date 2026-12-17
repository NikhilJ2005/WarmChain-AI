"""Plan preview: read authoritative records, run the pure allocator, write nothing."""

from __future__ import annotations

from app.domain.allocator import InvalidSnapshot, LotSnapshot, RequestSnapshot, plan_allocations
from app.domain.catalog import SHELTERS
from app.errors import ServiceUnavailable
from app.repo.dynamo import Store
from app.schemas import ItemSummaryView, PlanLineView, PlanView, ShortageView
from app.services.operations import now_iso


def build_plan(store: Store, item_type: str | None = None) -> PlanView:
    raw_lots = store.scan_all("inventory")
    raw_reqs = store.scan_all("requests")
    if item_type:
        raw_lots = [l for l in raw_lots if l["item_type"] == item_type]
        raw_reqs = [r for r in raw_reqs if r["item_type"] == item_type]
    lots = [
        LotSnapshot(l["lot_id"], l["item_type"], l["collection_point"], l["available_qty"], l["created_at"], l["version"])
        for l in raw_lots
    ]
    reqs = [
        RequestSnapshot(
            r["request_id"], r["shelter_id"], r["item_type"], r["requested_qty"], r["reserved_qty"],
            r["delivered_qty"], r["priority"], r["created_at"], r["version"], r.get("preferred_point"),
        )
        for r in raw_reqs
    ]
    try:
        plan = plan_allocations(lots, reqs)
    except InvalidSnapshot as exc:  # would mean a broken invariant in storage
        raise ServiceUnavailable(f"Stored balances are inconsistent ({exc}); planning refused.", code="INVALID_SNAPSHOT") from exc

    by_id = {r.request_id: r for r in reqs}
    return PlanView(
        lines=[
            PlanLineView(
                request_id=l.request_id,
                shelter_id=by_id[l.request_id].shelter_id,
                shelter_name=SHELTERS.get(by_id[l.request_id].shelter_id, by_id[l.request_id].shelter_id),
                priority=by_id[l.request_id].priority,
                lot_id=l.lot_id,
                item_type=l.item_type,
                quantity=l.quantity,
                collection_point=l.collection_point,
                from_preferred_point=l.from_preferred_point,
                request_version=l.request_version,
                lot_version=l.lot_version,
            )
            for l in plan.lines
        ],
        shortages=[
            ShortageView(
                request_id=s.request_id,
                shelter_id=by_id[s.request_id].shelter_id,
                shelter_name=SHELTERS.get(by_id[s.request_id].shelter_id, by_id[s.request_id].shelter_id),
                priority=by_id[s.request_id].priority,
                item_type=s.item_type,
                unmet_qty=s.unmet_qty,
            )
            for s in plan.shortages
        ],
        planned_units=plan.planned_units,
        unmet_units=plan.unmet_units,
        by_item={k: ItemSummaryView(**v.__dict__) for k, v in plan.by_item.items()},
        generated_at=now_iso(),
    )
