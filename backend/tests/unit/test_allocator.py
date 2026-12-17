"""T02 deterministic planning, plus randomized property checks."""

import random

import pytest

from app.domain.allocator import InvalidSnapshot, LotSnapshot, RequestSnapshot, plan_allocations


def lot(lot_id, qty, item="blanket", point="central", created="2026-12-17T10:00:00.000Z", version=1):
    return LotSnapshot(lot_id, item, point, qty, created, version)


def req(rid, need, priority="normal", item="blanket", created="2026-12-17T11:00:00.000Z",
        reserved=0, delivered=0, preferred=None, shelter="shelter-a", version=1):
    return RequestSnapshot(rid, shelter, item, need, reserved, delivered, priority, created, version, preferred)


PDF_LOTS = [lot("LOT-CENTRAL", 120)]
PDF_REQS = [
    req("REQ-C", 50, "normal", created="2026-12-17T11:00:00.000Z"),
    req("REQ-B", 40, "high", created="2026-12-17T11:01:00.000Z"),
    req("REQ-A", 60, "urgent", created="2026-12-17T11:02:00.000Z"),
]


def test_pdf_scenario_120_stock_150_demand():
    plan = plan_allocations(PDF_LOTS, PDF_REQS)
    assert [(l.request_id, l.quantity) for l in plan.lines] == [("REQ-A", 60), ("REQ-B", 40), ("REQ-C", 20)]
    assert [(s.request_id, s.unmet_qty) for s in plan.shortages] == [("REQ-C", 30)]
    assert (plan.planned_units, plan.unmet_units) == (120, 30)
    s = plan.by_item["blanket"]
    assert (s.available, s.needed, s.planned, s.unmet) == (120, 150, 120, 30)


def test_input_order_does_not_change_the_plan():
    base = plan_allocations(PDF_LOTS, PDF_REQS)
    for seed in range(20):
        shuffled = PDF_REQS[:]
        random.Random(seed).shuffle(shuffled)
        assert plan_allocations(PDF_LOTS, shuffled) == base


def test_same_priority_served_oldest_first_then_by_id():
    reqs = [
        req("REQ-2", 50, created="2026-12-17T11:00:00.000Z"),
        req("REQ-1", 50, created="2026-12-17T11:00:00.000Z"),
        req("REQ-0", 50, created="2026-12-17T12:00:00.000Z"),
    ]
    plan = plan_allocations([lot("L", 100)], reqs)
    assert [l.request_id for l in plan.lines] == ["REQ-1", "REQ-2"]
    assert [s.request_id for s in plan.shortages] == ["REQ-0"]


def test_item_mismatch_never_allocates():
    plan = plan_allocations([lot("L", 100, item="jacket")], [req("R", 10, item="blanket")])
    assert plan.lines == ()
    assert [(s.request_id, s.unmet_qty) for s in plan.shortages] == [("R", 10)]


def test_empty_stock_everything_is_shortage():
    plan = plan_allocations([], [req("R", 10)])
    assert plan.lines == () and plan.unmet_units == 10
    assert plan_allocations([], []).lines == ()


def test_existing_reservations_and_deliveries_reduce_need():
    plan = plan_allocations([lot("L", 100)], [req("R", 60, reserved=30, delivered=20)])
    assert [(l.request_id, l.quantity) for l in plan.lines] == [("R", 10)]


def test_fully_covered_requests_are_skipped():
    plan = plan_allocations([lot("L", 100)], [req("R", 60, reserved=60)])
    assert plan.lines == () and plan.shortages == ()


def test_splits_across_lots_oldest_donation_first():
    lots = [
        lot("LOT-Z", 30, created="2026-12-17T09:00:00.000Z"),
        lot("LOT-A", 30, created="2026-12-17T10:00:00.000Z"),
        lot("LOT-M", 30, created="2026-12-17T09:00:00.000Z"),
    ]
    plan = plan_allocations(lots, [req("R", 70)])
    # 09:00 lots first (tie broken by ID), then the 10:00 lot
    assert [(l.lot_id, l.quantity) for l in plan.lines] == [("LOT-M", 30), ("LOT-Z", 30), ("LOT-A", 10)]


def test_preferred_point_first_then_fallback_is_flagged():
    lots = [
        lot("L-CENTRAL", 50, point="central", created="2026-12-17T08:00:00.000Z"),
        lot("L-NORTH", 20, point="north", created="2026-12-17T09:00:00.000Z"),
    ]
    plan = plan_allocations(lots, [req("R", 60, preferred="north")])
    assert [(l.lot_id, l.quantity, l.from_preferred_point) for l in plan.lines] == [
        ("L-NORTH", 20, True),
        ("L-CENTRAL", 40, False),
    ]
    no_pref = plan_allocations(lots, [req("R", 10)])
    assert no_pref.lines[0].from_preferred_point is None


def test_lines_carry_source_versions():
    plan = plan_allocations([lot("L", 10, version=7)], [req("R", 5, version=3)])
    assert (plan.lines[0].lot_version, plan.lines[0].request_version) == (7, 3)


@pytest.mark.parametrize(
    "lots,reqs",
    [
        ([lot("L", -1)], []),
        ([lot("L", 1), lot("L", 2)], []),
        ([], [req("R", 10, reserved=8, delivered=5)]),
        ([], [req("R", 10, priority="asap")]),
        ([], [req("R", 1), req("R", 2)]),
    ],
    ids=["negative-lot", "duplicate-lot", "over-committed-request", "unknown-priority", "duplicate-request"],
)
def test_impossible_snapshots_are_rejected(lots, reqs):
    with pytest.raises(InvalidSnapshot):
        plan_allocations(lots, reqs)


def test_randomized_properties():
    """300 random scenarios: never over-allocate a lot or over-fill a request,
    items always match, conservation holds, and shuffling inputs changes nothing."""
    items, points, prios = ["blanket", "jacket", "sweater"], ["central", "north"], ["urgent", "high", "normal"]
    for seed in range(300):
        rnd = random.Random(seed)
        lots = [
            lot(f"L{i:02d}", rnd.randint(0, 80), rnd.choice(items), rnd.choice(points),
                f"2026-12-17T{rnd.randint(0, 23):02d}:00:00.000Z")
            for i in range(rnd.randint(0, 8))
        ]
        reqs = []
        for i in range(rnd.randint(0, 8)):
            q = rnd.randint(1, 120)
            r_ = rnd.randint(0, q)
            d_ = rnd.randint(0, q - r_)
            reqs.append(req(f"R{i:02d}", q, rnd.choice(prios), rnd.choice(items),
                            f"2026-12-17T{rnd.randint(0, 23):02d}:{rnd.randint(0, 59):02d}:00.000Z",
                            r_, d_, rnd.choice([None, *points])))
        plan = plan_allocations(lots, reqs)
        lot_by_id = {l.lot_id: l for l in lots}
        req_by_id = {r.request_id: r for r in reqs}
        used: dict[str, int] = {}
        got: dict[str, int] = {}
        for line in plan.lines:
            assert line.quantity > 0
            assert line.item_type == lot_by_id[line.lot_id].item_type == req_by_id[line.request_id].item_type
            used[line.lot_id] = used.get(line.lot_id, 0) + line.quantity
            got[line.request_id] = got.get(line.request_id, 0) + line.quantity
        for lid, n in used.items():
            assert n <= lot_by_id[lid].available_qty
        for r in reqs:
            unmet = sum(s.unmet_qty for s in plan.shortages if s.request_id == r.request_id)
            assert got.get(r.request_id, 0) + unmet == max(r.remaining_need, 0)
        for item, s in plan.by_item.items():
            assert s.planned + s.unmet == s.needed
            assert s.planned <= s.available
        shuffled_lots, shuffled_reqs = lots[:], reqs[:]
        rnd.shuffle(shuffled_lots)
        rnd.shuffle(shuffled_reqs)
        assert plan_allocations(shuffled_lots, shuffled_reqs) == plan
