from fastapi import APIRouter, Depends, Path

from app.repo.dynamo import Store
from app.routers.deps import get_idempotency_key, get_store, require_organizer, respond
from app.schemas import RequestCreate, RequestList, RequestUpdate, ShelterRequest
from app.services import requests as svc
from app.services.operations import Actor, OperationContext

router = APIRouter(tags=["requests"])

RequestId = Path(pattern=r"^REQ-[0-9A-F]{10}$")


@router.get("/requests", response_model=RequestList)
def list_requests(store: Store = Depends(get_store)) -> RequestList:
    """All shelter requests in allocation order (priority, age, ID)."""
    return RequestList(requests=svc.list_requests(store))


@router.get("/requests/{request_id}", response_model=ShelterRequest)
def get_request(request_id: str = RequestId, store: Store = Depends(get_store)) -> ShelterRequest:
    return svc.get_request(store, request_id)


@router.post("/requests", status_code=201, response_model=ShelterRequest)
def create_request(
    body: RequestCreate,
    actor: Actor = Depends(require_organizer),
    key: str = Depends(get_idempotency_key),
    store: Store = Depends(get_store),
):
    ctx = OperationContext(key, actor, "request.create", body.model_dump(mode="json"))
    return respond(svc.create_request(store, ctx, body))


@router.patch("/requests/{request_id}", response_model=ShelterRequest)
def update_request(
    body: RequestUpdate,
    request_id: str = RequestId,
    actor: Actor = Depends(require_organizer),
    key: str = Depends(get_idempotency_key),
    store: Store = Depends(get_store),
):
    """Change quantity and/or priority. Requires expected_version (optimistic lock);
    never below reserved + delivered."""
    payload = {"request_id": request_id, **body.model_dump(mode="json", exclude_none=True)}
    ctx = OperationContext(key, actor, "request.update", payload)
    return respond(svc.update_request(store, ctx, request_id, body))
