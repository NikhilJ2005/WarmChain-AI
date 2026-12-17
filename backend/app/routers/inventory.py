from fastapi import APIRouter, Depends, Query

from app.domain.catalog import ItemType
from app.repo.dynamo import Store
from app.routers.deps import get_store
from app.schemas import InventoryView
from app.services.inventory import inventory_view

router = APIRouter(tags=["inventory"])


@router.get("/inventory", response_model=InventoryView)
def inventory(
    item_type: ItemType | None = Query(default=None),
    collection_point: str | None = Query(default=None, max_length=40),
    store: Store = Depends(get_store),
) -> InventoryView:
    """Lots with available/reserved/delivered quantities, plus totals. Read-only."""
    return inventory_view(store, item_type.value if item_type else None, collection_point)
