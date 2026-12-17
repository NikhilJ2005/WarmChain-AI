"""Deterministic, priority-based allocation planner.

Pure function: no database, network or clock. Given the same snapshots it
always returns the same plan, whatever order the inputs arrive in.

Algorithm (O(R log R + R x L log L) for R requests and L lots):
  1. Validate snapshot balances; copy each lot's available quantity into a
     working balance (the inputs are never mutated).
  2. Sort requests by organizer priority, then created_at, then request_id.
  3. For each request, consider only lots of the same item, ordered by:
     preferred point first (if any), then oldest donation, then lot_id.
     Take min(remaining need, remaining lot balance) until the need is met
     or matching stock runs out.
  4. Any unmet remainder becomes a shortage.

This is a feasible priority allocator, not a global optimiser: it does not
balance fairness across shelters or minimise travel. Those are documented
limitations, not hidden ones.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.catalog import PRIORITY_RANK


class InvalidSnapshot(ValueError):
    """A record's balances are impossible; planning must not proceed."""


@dataclass(frozen=True)
class LotSnapshot:
    lot_id: str
    item_type: str
    collection_point: str
    available_qty: int
    created_at: str
    version: int


@dataclass(frozen=True)
class RequestSnapshot:
    request_id: str
    shelter_id: str
    item_type: str
    requested_qty: int
    reserved_qty: int
    delivered_qty: int
    priority: str
    created_at: str
    version: int
    preferred_point: str | None = None

    @property
    def remaining_need(self) -> int:
        return self.requested_qty - self.reserved_qty - self.delivered_qty


@dataclass(frozen=True)
class PlanLine:
    request_id: str
    lot_id: str
    item_type: str
    quantity: int
    collection_point: str
    from_preferred_point: bool | None  # None when the request states no preference
    request_version: int
    lot_version: int


@dataclass(frozen=True)
class Shortage:
    request_id: str
    item_type: str
    unmet_qty: int


@dataclass(frozen=True)
class ItemSummary:
    available: int  # unreserved stock before this plan
    needed: int  # remaining need before this plan
    planned: int
    unmet: int


@dataclass(frozen=True)
class Plan:
    lines: tuple[PlanLine, ...]
    shortages: tuple[Shortage, ...]
    by_item: dict[str, ItemSummary] = field(default_factory=dict)

    @property
    def planned_units(self) -> int:
        return sum(line.quantity for line in self.lines)

    @property
    def unmet_units(self) -> int:
        return sum(s.unmet_qty for s in self.shortages)


def request_order_key(r: RequestSnapshot) -> tuple:
    return (PRIORITY_RANK[r.priority], r.created_at, r.request_id)


def _validate(lots: list[LotSnapshot], requests: list[RequestSnapshot]) -> None:
    seen: set[str] = set()
    for lot in lots:
        if lot.lot_id in seen:
            raise InvalidSnapshot(f"duplicate lot {lot.lot_id}")
        seen.add(lot.lot_id)
        if lot.available_qty < 0:
            raise InvalidSnapshot(f"lot {lot.lot_id} has negative available quantity")
    seen.clear()
    for r in requests:
        if r.request_id in seen:
            raise InvalidSnapshot(f"duplicate request {r.request_id}")
        seen.add(r.request_id)
        if r.priority not in PRIORITY_RANK:
            raise InvalidSnapshot(f"request {r.request_id} has unknown priority {r.priority!r}")
        if min(r.requested_qty, r.reserved_qty, r.delivered_qty) < 0 or r.remaining_need < 0:
            raise InvalidSnapshot(f"request {r.request_id} has impossible balances")


def plan_allocations(lots: list[LotSnapshot], requests: list[RequestSnapshot]) -> Plan:
    _validate(lots, requests)
    balance = {lot.lot_id: lot.available_qty for lot in lots}
    lines: list[PlanLine] = []
    shortages: list[Shortage] = []

    for req in sorted(requests, key=request_order_key):
        need = req.remaining_need
        if need <= 0:
            continue
        candidates = sorted(
            (lot for lot in lots if lot.item_type == req.item_type and balance[lot.lot_id] > 0),
            key=lambda lot: (
                0 if req.preferred_point is None or lot.collection_point == req.preferred_point else 1,
                lot.created_at,
                lot.lot_id,
            ),
        )
        for lot in candidates:
            if need == 0:
                break
            take = min(need, balance[lot.lot_id])
            balance[lot.lot_id] -= take
            need -= take
            lines.append(
                PlanLine(
                    request_id=req.request_id,
                    lot_id=lot.lot_id,
                    item_type=req.item_type,
                    quantity=take,
                    collection_point=lot.collection_point,
                    from_preferred_point=None if req.preferred_point is None else lot.collection_point == req.preferred_point,
                    request_version=req.version,
                    lot_version=lot.version,
                )
            )
        if need > 0:
            shortages.append(Shortage(req.request_id, req.item_type, need))

    items = sorted({lot.item_type for lot in lots} | {r.item_type for r in requests})
    by_item = {
        item: ItemSummary(
            available=sum(lot.available_qty for lot in lots if lot.item_type == item),
            needed=sum(max(r.remaining_need, 0) for r in requests if r.item_type == item),
            planned=sum(line.quantity for line in lines if line.item_type == item),
            unmet=sum(s.unmet_qty for s in shortages if s.item_type == item),
        )
        for item in items
    }
    return Plan(lines=tuple(lines), shortages=tuple(shortages), by_item=by_item)
