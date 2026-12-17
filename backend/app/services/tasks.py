"""Delivery tasks: approval creates them; the volunteer lifecycle comes in Milestone D."""

from __future__ import annotations

from app.domain.catalog import SHELTERS
from app.repo.dynamo import Store
from app.repo.schema import TASKS_STATUS_INDEX
from app.schemas import Task


def to_task(raw: dict) -> Task:
    return Task(**{**{k: v for k, v in raw.items() if k in Task.model_fields}, "shelter_name": SHELTERS.get(raw["shelter_id"], raw["shelter_id"])})


def list_tasks(store: Store, status: str | None = None, volunteer_id: str | None = None) -> list[Task]:
    if status:
        # Volunteer board access pattern: the status GSI avoids a table scan.
        items = store.query_index("tasks", TASKS_STATUS_INDEX, "status", status)
    else:
        items = store.scan_all("tasks")
    tasks = [to_task(t) for t in items]
    if volunteer_id:
        tasks = [t for t in tasks if t.volunteer_id == volunteer_id]
    return sorted(tasks, key=lambda t: (t.created_at, t.task_id))
