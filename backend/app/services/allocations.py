"""Atomic approval of one plan line.

One TransactWriteItems with four items:
  1. Update lot:     available -= q, reserved += q   IF available >= q AND item matches
  2. Update request: reserved += q                    IF version = expected (re-validated below)
  3. Put task:       status OPEN, quantity q          IF the task ID is new
  4. Put receipt     (added by run_operation)

The lot guard is "enough stock left" rather than the lot version, so two
approvals drawing on one large lot both succeed when stock suffices, while
over-reservation stays impossible. The request keeps the strict version
check: any demand edit or other approval since the plan makes it stale.
"""

from __future__ import annotations

from app.domain.catalog import SHELTERS
from app.errors import Conflict, NotFound
from app.repo.dynamo import Store, TxWrite, to_attr, to_item
from app.schemas import ApproveLine, Lot
from app.services.operations import OperationContext, OperationResult, Planned, now_iso, run_operation, short_hash, units
from app.services.requests import to_view as request_view
from app.services.tasks import to_task


def task_id_for(operation_id: str) -> str:
    return f"TASK-{short_hash(operation_id)}"


def approve_line(store: Store, ctx: OperationContext, body: ApproveLine) -> OperationResult:
    def plan() -> Planned:
        lot = store.get("inventory", {"lot_id": body.lot_id})
        if not lot:
            raise NotFound(f"Lot {body.lot_id} does not exist.", code="LOT_NOT_FOUND")
        req = store.get("requests", {"request_id": body.request_id})
        if not req:
            raise NotFound(f"Request {body.request_id} does not exist.", code="REQUEST_NOT_FOUND")
        if lot["item_type"] != req["item_type"]:
            raise Conflict(
                f"Lot holds {lot['item_type']} but the request needs {req['item_type']}.", code="ITEM_MISMATCH"
            )
        if req["version"] != body.expected_request_version:
            raise Conflict(
                "This request changed since the plan was made. The plan has been refreshed; review it and approve again.",
                code="STALE_PLAN",
                details={"expected_request_version": body.expected_request_version, "current_version": req["version"]},
            )
        remaining = req["requested_qty"] - req["reserved_qty"] - req["delivered_qty"]
        if body.quantity > remaining:
            raise Conflict(
                f"Only {remaining} still needed for this request.", code="EXCEEDS_NEED", details={"remaining_need": remaining}
            )
        if body.quantity > lot["available_qty"]:
            raise Conflict(
                f"Only {lot['available_qty']} {lot['item_type']}(s) left in {body.lot_id}. Refresh the plan.",
                code="INSUFFICIENT_STOCK",
                details={"available_qty": lot["available_qty"]},
            )

        ts = now_iso()
        q = body.quantity
        task = {
            "task_id": task_id_for(ctx.operation_id),
            "status": "OPEN",
            "lot_id": body.lot_id,
            "request_id": body.request_id,
            "item_type": lot["item_type"],
            "quantity": q,
            "collection_point": lot["collection_point"],
            "shelter_id": req["shelter_id"],
            "version": 1,
            "created_at": ts,
            "updated_at": ts,
            "created_by": str(ctx.actor),
            "operation_id": ctx.operation_id,
        }
        writes = [
            TxWrite(
                item={
                    "Update": {
                        "TableName": store.table("inventory"),
                        "Key": {"lot_id": {"S": body.lot_id}},
                        "UpdateExpression": "SET available_qty = available_qty - :q, reserved_qty = reserved_qty + :q, "
                        "version = version + :one, updated_at = :ts",
                        "ConditionExpression": "available_qty >= :q AND item_type = :it",
                        "ExpressionAttributeValues": {
                            ":q": to_attr(q), ":one": to_attr(1), ":ts": to_attr(ts), ":it": to_attr(lot["item_type"]),
                        },
                    }
                },
                conflict_code="INSUFFICIENT_STOCK",
                conflict_message="Another approval took this stock first. Refresh the plan.",
            ),
            TxWrite(
                item={
                    "Update": {
                        "TableName": store.table("requests"),
                        "Key": {"request_id": {"S": body.request_id}},
                        "UpdateExpression": "SET reserved_qty = reserved_qty + :q, version = version + :one, updated_at = :ts",
                        "ConditionExpression": "version = :ev",
                        "ExpressionAttributeValues": {
                            ":q": to_attr(q), ":one": to_attr(1), ":ts": to_attr(ts), ":ev": to_attr(body.expected_request_version),
                        },
                    }
                },
                conflict_code="STALE_PLAN",
                conflict_message="This request changed while approving. Refresh the plan.",
            ),
            TxWrite(
                item={
                    "Put": {
                        "TableName": store.table("tasks"),
                        "Item": to_item(task),
                        "ConditionExpression": "attribute_not_exists(task_id)",
                    }
                },
                conflict_code="DUPLICATE_TASK",
                conflict_message="A task with this ID already exists.",
            ),
        ]

        new_lot = {**lot, "available_qty": lot["available_qty"] - q, "reserved_qty": lot["reserved_qty"] + q,
                   "version": lot["version"] + 1}
        new_req = {**req, "reserved_qty": req["reserved_qty"] + q, "version": req["version"] + 1, "updated_at": ts}
        shelter = SHELTERS.get(req["shelter_id"], req["shelter_id"])
        return Planned(
            writes=writes,
            result={
                "operation_id": ctx.operation_id,
                "task": to_task(task).model_dump(mode="json"),
                "lot": Lot(**{k: v for k, v in new_lot.items() if k in Lot.model_fields}).model_dump(mode="json"),
                "request": request_view(new_req).model_dump(mode="json"),
            },
            entity_ids=[task["task_id"], body.lot_id, body.request_id],
            summary=f"Approved {units(q, lot['item_type'])} from {body.lot_id} for {shelter}; task {task['task_id']} open",
            status_code=201,
        )

    return run_operation(store, ctx, plan)
