import hmac
from typing import Literal

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, ConfigDict

from app.config import get_settings
from app.errors import Forbidden
from app.repo.dynamo import Store
from app.routers.deps import get_store
from app.services.demo import reset_demo

router = APIRouter(tags=["admin"])

MIN_KEY_LENGTH = 12


class ResetBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: Literal["winter-night", "empty"] = "winter-night"


@router.post("/admin/reset")
def reset(body: ResetBody, x_demo_key: str | None = Header(default=None), store: Store = Depends(get_store)) -> dict:
    """Wipe all demo data and seed a clean scenario. Requires the X-Demo-Key set at deploy time."""
    configured = get_settings().demo_reset_key
    if not configured or len(configured) < MIN_KEY_LENGTH:
        raise Forbidden("Demo reset is disabled on this deployment (no DemoResetKey configured).", code="RESET_DISABLED")
    if not x_demo_key or not hmac.compare_digest(x_demo_key.encode(), configured.encode()):
        raise Forbidden("Wrong or missing demo key.", code="BAD_DEMO_KEY")
    return reset_demo(store, body.scenario, requested_by="demo-key holder")
