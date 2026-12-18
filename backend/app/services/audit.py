"""Audit log: every committed change has a receipt in the operations table.

Read with a bounded scan sorted newest first. Production scale would add a
time-ordered index (or stream receipts to an analytics store); documented
as a limitation.
"""

from __future__ import annotations

from app.repo.dynamo import Store
from app.schemas import AuditEntry, AuditPage

MAX_SCAN = 5000


def to_entry(raw: dict) -> AuditEntry:
    return AuditEntry(
        operation_id=raw["operation_id"],
        created_at=raw["created_at"],
        actor=raw.get("actor", "unknown"),
        actor_role=raw.get("actor_role", raw.get("actor", ":").split(":")[0]),
        action=raw.get("action", "unknown"),
        summary=raw.get("summary", ""),
        entity_ids=list(raw.get("entity_ids") or []),
        status_code=int(raw.get("status_code", 200)),
    )


def all_entries(store: Store) -> list[AuditEntry]:
    entries = [to_entry(r) for r in store.scan_all("operations", max_items=MAX_SCAN)]
    return sorted(entries, key=lambda e: (e.created_at, e.operation_id), reverse=True)


def audit_page(
    store: Store,
    *,
    limit: int = 50,
    offset: int = 0,
    action: str | None = None,
    actor: str | None = None,
    entity_id: str | None = None,
) -> AuditPage:
    entries = all_entries(store)
    actions = sorted({e.action for e in entries})
    if action:
        entries = [e for e in entries if e.action == action]
    if actor:
        needle = actor.lower()
        entries = [e for e in entries if needle in e.actor.lower()]
    if entity_id:
        needle = entity_id.upper()
        entries = [e for e in entries if any(needle in i for i in e.entity_ids)]
    return AuditPage(entries=entries[offset : offset + limit], total=len(entries), offset=offset, limit=limit, actions=actions)
