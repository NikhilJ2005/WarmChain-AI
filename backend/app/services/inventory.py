"""Read-only stock views. Totals are always aggregated from lot records,
never kept as a separately mutable counter."""

from __future__ import annotations

from app.repo.dynamo import Store
from app.schemas import InventoryView, Lot, StockTotals

_FIELDS = ("accepted_qty", "available_qty", "reserved_qty", "delivered_qty")


def list_lots(store: Store, item_type: str | None = None, collection_point: str | None = None) -> list[Lot]:
    lots = [Lot(**{k: v for k, v in raw.items() if k in Lot.model_fields}) for raw in store.scan_all("inventory")]
    if item_type:
        lots = [lot for lot in lots if lot.item_type.value == item_type]
    if collection_point:
        lots = [lot for lot in lots if lot.collection_point == collection_point]
    return sorted(lots, key=lambda lot: (lot.collection_point, lot.item_type.value, lot.created_at, lot.lot_id))


def _add(totals: dict[str, StockTotals], key: str, lot: Lot) -> None:
    t = totals.setdefault(key, StockTotals())
    for f in _FIELDS:
        setattr(t, f, getattr(t, f) + getattr(lot, f))


def inventory_view(store: Store, item_type: str | None = None, collection_point: str | None = None) -> InventoryView:
    lots = list_lots(store, item_type, collection_point)
    by_item: dict[str, StockTotals] = {}
    by_point: dict[str, StockTotals] = {}
    for lot in lots:
        _add(by_item, lot.item_type.value, lot)
        _add(by_point, lot.collection_point, lot)
    return InventoryView(lots=lots, totals_by_item=by_item, totals_by_point=by_point)
