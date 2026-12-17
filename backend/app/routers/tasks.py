from fastapi import APIRouter, Depends, Path

from app.repo.dynamo import Store
from app.routers.deps import get_actor, get_idempotency_key, get_store, respond
from app.schemas import IntegrityReport, Task, TaskCancel, TaskChangeResult, TaskRedirect, TaskTransition
from app.services import task_actions
from app.services.integrity import integrity_report
from app.services.operations import Actor, OperationContext
from app.errors import NotFound
from app.services.tasks import to_task

router = APIRouter(tags=["tasks"])

TaskId = Path(pattern=r"^TASK-[0-9A-F]{10}$")


@router.get("/tasks/{task_id}", response_model=Task)
def get_task(task_id: str = TaskId, store: Store = Depends(get_store)) -> Task:
    raw = store.get("tasks", {"task_id": task_id})
    if not raw:
        raise NotFound(f"Task {task_id} does not exist.", code="TASK_NOT_FOUND")
    return to_task(raw)


def _ctx(key: str, actor: Actor, action: str, task_id: str, body) -> OperationContext:
    return OperationContext(key, actor, action, {"task_id": task_id, **body.model_dump(mode="json", exclude_none=True)})


@router.post("/tasks/{task_id}/claim", response_model=TaskChangeResult)
def claim(body: TaskTransition, task_id: str = TaskId, actor: Actor = Depends(get_actor),
          key: str = Depends(get_idempotency_key), store: Store = Depends(get_store)):
    """OPEN -> CLAIMED by the calling volunteer. Exactly one concurrent claim can win."""
    return respond(task_actions.claim(store, _ctx(key, actor, "task.claim", task_id, body), task_id, body))


@router.post("/tasks/{task_id}/release", response_model=TaskChangeResult)
def release(body: TaskTransition, task_id: str = TaskId, actor: Actor = Depends(get_actor),
            key: str = Depends(get_idempotency_key), store: Store = Depends(get_store)):
    """CLAIMED -> OPEN by the volunteer who claimed it (before pickup). Stock stays reserved."""
    return respond(task_actions.release(store, _ctx(key, actor, "task.release", task_id, body), task_id, body))


@router.post("/tasks/{task_id}/collect", response_model=TaskChangeResult)
def collect(body: TaskTransition, task_id: str = TaskId, actor: Actor = Depends(get_actor),
            key: str = Depends(get_idempotency_key), store: Store = Depends(get_store)):
    return respond(task_actions.collect(store, _ctx(key, actor, "task.collect", task_id, body), task_id, body))


@router.post("/tasks/{task_id}/deliver", response_model=TaskChangeResult)
def deliver(body: TaskTransition, task_id: str = TaskId, actor: Actor = Depends(get_actor),
            key: str = Depends(get_idempotency_key), store: Store = Depends(get_store)):
    """COLLECTED -> DELIVERED; reserved units become delivered on the lot and request, atomically."""
    return respond(task_actions.deliver(store, _ctx(key, actor, "task.deliver", task_id, body), task_id, body))


@router.post("/tasks/{task_id}/cancel", response_model=TaskChangeResult)
def cancel(body: TaskCancel, task_id: str = TaskId, actor: Actor = Depends(get_actor),
           key: str = Depends(get_idempotency_key), store: Store = Depends(get_store)):
    """Organizer only, before pickup: reserved units return to available stock."""
    return respond(task_actions.cancel(store, _ctx(key, actor, "task.cancel", task_id, body), task_id, body))


@router.post("/tasks/{task_id}/redirect", response_model=TaskChangeResult)
def redirect(body: TaskRedirect, task_id: str = TaskId, actor: Actor = Depends(get_actor),
             key: str = Depends(get_idempotency_key), store: Store = Depends(get_store)):
    """Organizer only: send an in-flight task to another shelter that still needs the same item."""
    return respond(task_actions.redirect(store, _ctx(key, actor, "task.redirect", task_id, body), task_id, body))


@router.get("/integrity", response_model=IntegrityReport, tags=["health"])
def integrity(store: Store = Depends(get_store)) -> IntegrityReport:
    """Recompute every balance invariant from stored records."""
    return integrity_report(store)
