"""Live balance check over all records (powers GET /integrity and the dashboard badge)."""

from __future__ import annotations

from collections import Counter

from app.domain.invariants import check_invariants
from app.repo.dynamo import Store
from app.schemas import IntegrityReport
from app.services.operations import now_iso


def integrity_report(store: Store) -> IntegrityReport:
    lots = store.scan_all("inventory")
    reqs = store.scan_all("requests")
    tasks = store.scan_all("tasks")
    violations = check_invariants(lots, reqs, tasks)
    return IntegrityReport(
        ok=not violations,
        violations=violations,
        lots=len(lots),
        requests=len(reqs),
        tasks=len(tasks),
        tasks_by_status=dict(Counter(t["status"] for t in tasks)),
        checked_at=now_iso(),
    )
