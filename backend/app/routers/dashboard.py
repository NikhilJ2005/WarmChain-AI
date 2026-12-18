from fastapi import APIRouter, Depends, Query

from app.repo.dynamo import Store
from app.routers.deps import get_store
from app.schemas import AuditPage, DashboardView
from app.services.audit import audit_page
from app.services.dashboard import dashboard as build_dashboard

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard", response_model=DashboardView)
def dashboard(store: Store = Depends(get_store)) -> DashboardView:
    """Stock, demand, shortage after planning, tasks by status, integrity, recent activity. Read-only."""
    return build_dashboard(store)


@router.get("/audit", response_model=AuditPage)
def audit(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=5000),
    action: str | None = Query(default=None, max_length=40),
    actor: str | None = Query(default=None, max_length=50),
    entity_id: str | None = Query(default=None, max_length=20),
    store: Store = Depends(get_store),
) -> AuditPage:
    """Committed operations, newest first: who did what, when, to which records."""
    return audit_page(store, limit=limit, offset=offset, action=action, actor=actor, entity_id=entity_id)
