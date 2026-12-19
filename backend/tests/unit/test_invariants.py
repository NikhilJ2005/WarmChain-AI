"""Every invariant rule is detected (they power the live 'balances reconcile' badge)."""

from app.domain.invariants import check_invariants

LOT = {"lot_id": "L", "accepted_qty": 10, "available_qty": 4, "reserved_qty": 4, "delivered_qty": 2}
REQ = {"request_id": "R", "requested_qty": 10, "reserved_qty": 4, "delivered_qty": 2}
OPEN = {"task_id": "T1", "lot_id": "L", "request_id": "R", "quantity": 4, "status": "CLAIMED"}
DONE = {"task_id": "T2", "lot_id": "L", "request_id": "R", "quantity": 2, "status": "DELIVERED"}


def test_consistent_state_has_no_violations():
    assert check_invariants([LOT], [REQ], [OPEN, DONE, {**OPEN, "task_id": "T3", "status": "CANCELLED"}]) == []


def problems(lots=None, reqs=None, tasks=None):
    return check_invariants(lots or [LOT], reqs or [REQ], tasks if tasks is not None else [OPEN, DONE])


def test_each_rule_is_detected():
    assert any("negative" in p for p in problems(lots=[{**LOT, "available_qty": -1, "accepted_qty": 5}]))
    assert any("accepted 11" in p for p in problems(lots=[{**LOT, "accepted_qty": 11}]))
    assert any("lot L: reserved 4 but" in p for p in problems(tasks=[DONE]))
    assert any("lot L: delivered 2 but" in p for p in problems(tasks=[OPEN]))
    assert any("impossible balances" in p for p in problems(reqs=[{**REQ, "requested_qty": 5}]))
    assert any("request R: reserved 4 but" in p for p in problems(tasks=[{**OPEN, "request_id": "X"}, DONE]))
    assert any("request R: delivered 2 but" in p for p in problems(tasks=[OPEN, {**DONE, "request_id": "X"}]))
    assert any("non-positive" in p for p in problems(tasks=[OPEN, DONE, {**DONE, "task_id": "T9", "quantity": 0, "status": "CANCELLED"}]))
