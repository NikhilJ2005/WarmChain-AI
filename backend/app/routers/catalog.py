from fastapi import APIRouter

from app.domain.catalog import COLLECTION_POINTS, MAX_DONATION_ROWS, MAX_QUANTITY, SHELTERS, ItemType, Priority
from app.schemas import Catalog

router = APIRouter(tags=["catalog"])


@router.get("/catalog", response_model=Catalog)
def catalog() -> Catalog:
    """Fixed synthetic catalog the UI uses for its dropdowns."""
    return Catalog(
        item_types=[i.value for i in ItemType],
        priorities=[p.value for p in Priority],
        collection_points=COLLECTION_POINTS,
        shelters=SHELTERS,
        max_quantity=MAX_QUANTITY,
        max_donation_rows=MAX_DONATION_ROWS,
    )
