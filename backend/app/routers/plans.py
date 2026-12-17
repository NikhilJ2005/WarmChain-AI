from fastapi import APIRouter, Body, Depends, Query

from app.domain.catalog import ItemType
from app.repo.dynamo import Store
from app.routers.deps import get_idempotency_key, get_store, require_organizer, respond
from app.schemas import ApprovalResult, ApproveLine, PlanRequest, PlanView, TaskList
from app.services.allocations import approve_line
from app.services.operations import Actor, OperationContext
from app.services.plans import build_plan
from app.services.tasks import list_tasks

router = APIRouter(tags=["planning"])


@router.post("/plans", response_model=PlanView)
def preview_plan(body: PlanRequest | None = Body(default=None), store: Store = Depends(get_store)) -> PlanView:
    """Compute allocations and shortages from current records. Writes nothing."""
    return build_plan(store, body.item_type.value if body and body.item_type else None)


@router.post("/allocations/approve", status_code=201, response_model=ApprovalResult)
def approve(
    body: ApproveLine,
    actor: Actor = Depends(require_organizer),
    key: str = Depends(get_idempotency_key),
    store: Store = Depends(get_store),
):
    """Reserve stock for one plan line and open one delivery task, atomically."""
    ctx = OperationContext(key, actor, "allocation.approve", body.model_dump(mode="json"))
    return respond(approve_line(store, ctx, body))


@router.get("/tasks", response_model=TaskList, tags=["tasks"])
def tasks(
    status: str | None = Query(default=None, pattern="^(OPEN|CLAIMED|COLLECTED|DELIVERED|CANCELLED)$"),
    volunteer_id: str | None = Query(default=None, max_length=32),
    store: Store = Depends(get_store),
) -> TaskList:
    return TaskList(tasks=list_tasks(store, status, volunteer_id))
