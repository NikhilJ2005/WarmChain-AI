from fastapi import APIRouter, Depends

from app.repo.dynamo import Store
from app.routers.deps import get_idempotency_key, get_store, require_organizer, respond
from app.schemas import DonationConfirm, DonationConfirmed
from app.services.donations import confirm_donation
from app.services.operations import Actor, OperationContext

router = APIRouter(tags=["donations"])


@router.post("/donations/confirm", status_code=201, response_model=DonationConfirmed)
def confirm(
    body: DonationConfirm,
    actor: Actor = Depends(require_organizer),
    key: str = Depends(get_idempotency_key),
    store: Store = Depends(get_store),
):
    """Store organizer-confirmed rows as inventory lots in one transaction."""
    ctx = OperationContext(key, actor, "donation.confirm", body.model_dump(mode="json"))
    return respond(confirm_donation(store, ctx, body))
