"""Donation intake: confirmed rows become inventory lots, atomically."""

from __future__ import annotations

from app.repo.dynamo import Store, TxWrite, to_item
from app.schemas import DonationConfirm, Lot
from app.services.operations import OperationContext, OperationResult, Planned, now_iso, run_operation, short_hash


def lot_id_for(operation_id: str, index: int) -> str:
    """Stable derived ID: the same confirmation always produces the same lot IDs."""
    return f"LOT-{short_hash(operation_id, str(index))}"


def confirm_donation(store: Store, ctx: OperationContext, body: DonationConfirm) -> OperationResult:
    def plan() -> Planned:
        created_at = now_iso()
        lots: list[dict] = []
        writes: list[TxWrite] = []
        for i, row in enumerate(body.rows):
            lot = {
                "lot_id": lot_id_for(ctx.operation_id, i),
                "collection_point": row.collection_point,
                "item_type": row.item_type.value,
                "accepted_qty": row.quantity,
                "available_qty": row.quantity,
                "reserved_qty": 0,
                "delivered_qty": 0,
                "source_ref": row.source_ref,
                "version": 1,
                "created_at": created_at,
                "created_by": str(ctx.actor),
                "operation_id": ctx.operation_id,
            }
            lots.append(lot)
            writes.append(
                TxWrite(
                    item={
                        "Put": {
                            "TableName": store.table("inventory"),
                            "Item": to_item(lot),
                            "ConditionExpression": "attribute_not_exists(lot_id)",
                        }
                    },
                    conflict_code="DUPLICATE_LOT",
                    conflict_message="A lot with this ID already exists.",
                )
            )
        units = sum(r.quantity for r in body.rows)
        result = {
            "operation_id": ctx.operation_id,
            "lots": [Lot(**lot).model_dump(mode="json") for lot in lots],
        }
        return Planned(
            writes=writes,
            result=result,
            entity_ids=[lot["lot_id"] for lot in lots],
            summary=f"Confirmed donation: {len(lots)} lot(s), {units} unit(s)",
            status_code=201,
        )

    return run_operation(store, ctx, plan)
