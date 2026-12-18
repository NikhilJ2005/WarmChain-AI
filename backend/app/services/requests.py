"""Shelter demand: create, list in allocation order, and versioned edits."""

from __future__ import annotations

from app.domain.catalog import PRIORITY_RANK, SHELTERS
from app.errors import Conflict, NotFound
from app.repo.dynamo import Store, TxWrite, to_attr, to_item
from app.schemas import RequestCreate, RequestUpdate, ShelterRequest
from app.services.operations import OperationContext, OperationResult, Planned, now_iso, run_operation, short_hash, units


def request_id_for(operation_id: str) -> str:
    return f"REQ-{short_hash(operation_id)}"


def to_view(raw: dict) -> ShelterRequest:
    return ShelterRequest(
        request_id=raw["request_id"],
        shelter_id=raw["shelter_id"],
        shelter_name=SHELTERS.get(raw["shelter_id"], raw["shelter_id"]),
        item_type=raw["item_type"],
        requested_qty=raw["requested_qty"],
        reserved_qty=raw["reserved_qty"],
        delivered_qty=raw["delivered_qty"],
        remaining_need=raw["requested_qty"] - raw["reserved_qty"] - raw["delivered_qty"],
        priority=raw["priority"],
        preferred_point=raw.get("preferred_point"),
        version=raw["version"],
        created_at=raw["created_at"],
        updated_at=raw["updated_at"],
    )


def allocation_order_key(r: ShelterRequest) -> tuple:
    """Organizer priority, then oldest first, then stable ID."""
    return (PRIORITY_RANK[r.priority.value], r.created_at, r.request_id)


def list_requests(store: Store) -> list[ShelterRequest]:
    return sorted((to_view(raw) for raw in store.scan_all("requests")), key=allocation_order_key)


def get_request(store: Store, request_id: str) -> ShelterRequest:
    raw = store.get("requests", {"request_id": request_id})
    if not raw:
        raise NotFound(f"Request {request_id} does not exist.", code="REQUEST_NOT_FOUND")
    return to_view(raw)


def create_request(store: Store, ctx: OperationContext, body: RequestCreate) -> OperationResult:
    def plan() -> Planned:
        ts = now_iso()
        record = {
            "request_id": request_id_for(ctx.operation_id),
            "shelter_id": body.shelter_id,
            "item_type": body.item_type.value,
            "requested_qty": body.requested_qty,
            "reserved_qty": 0,
            "delivered_qty": 0,
            "priority": body.priority.value,
            "preferred_point": body.preferred_point,
            "version": 1,
            "created_at": ts,
            "updated_at": ts,
            "created_by": str(ctx.actor),
        }
        write = TxWrite(
            item={
                "Put": {
                    "TableName": store.table("requests"),
                    "Item": to_item(record),
                    "ConditionExpression": "attribute_not_exists(request_id)",
                }
            },
            conflict_code="DUPLICATE_REQUEST",
            conflict_message="A request with this ID already exists.",
        )
        view = to_view(record)
        return Planned(
            writes=[write],
            result=view.model_dump(mode="json"),
            entity_ids=[view.request_id],
            summary=f"Created request: {view.shelter_name} needs {units(view.requested_qty, view.item_type.value)} ({view.priority.value})",
            status_code=201,
        )

    return run_operation(store, ctx, plan)


def update_request(store: Store, ctx: OperationContext, request_id: str, body: RequestUpdate) -> OperationResult:
    def plan() -> Planned:
        current = get_request(store, request_id)
        if current.version != body.expected_version:
            raise Conflict(
                "This request changed since you loaded it. Refresh to see the latest numbers.",
                code="STALE_VERSION",
                details={"expected_version": body.expected_version, "current_version": current.version},
            )
        committed = current.reserved_qty + current.delivered_qty
        new_qty = body.requested_qty if body.requested_qty is not None else current.requested_qty
        if new_qty < committed:
            raise Conflict(
                f"Cannot reduce below {committed}: {current.reserved_qty} reserved and "
                f"{current.delivered_qty} delivered. Cancel unclaimed tasks first to release reserved units.",
                code="DEMAND_BELOW_COMMITTED",
                details={
                    "minimum_allowed": committed,
                    "reserved_qty": current.reserved_qty,
                    "delivered_qty": current.delivered_qty,
                },
            )
        new_priority = body.priority.value if body.priority is not None else current.priority.value
        ts = now_iso()
        # Optimistic lock: the write only lands if nobody changed the record
        # since we read it, so the committed-quantity check above still holds.
        write = TxWrite(
            item={
                "Update": {
                    "TableName": store.table("requests"),
                    "Key": {"request_id": {"S": request_id}},
                    "UpdateExpression": "SET requested_qty = :q, priority = :p, updated_at = :ts, version = version + :one",
                    "ConditionExpression": "version = :ev",
                    "ExpressionAttributeValues": {
                        ":q": to_attr(new_qty),
                        ":p": to_attr(new_priority),
                        ":ts": to_attr(ts),
                        ":one": to_attr(1),
                        ":ev": to_attr(body.expected_version),
                    },
                }
            },
            conflict_code="STALE_VERSION",
            conflict_message="This request changed while you were saving. Refresh and try again.",
            conflict_details={"expected_version": body.expected_version},
        )
        updated = ShelterRequest(
            **{
                **current.model_dump(),
                "requested_qty": new_qty,
                "priority": new_priority,
                "remaining_need": new_qty - committed,
                "version": current.version + 1,
                "updated_at": ts,
            }
        )
        changes = []
        if new_qty != current.requested_qty:
            changes.append(f"quantity {current.requested_qty}→{new_qty}")
        if new_priority != current.priority.value:
            changes.append(f"priority {current.priority.value}→{new_priority}")
        return Planned(
            writes=[write],
            result=updated.model_dump(mode="json"),
            entity_ids=[request_id],
            summary=f"Updated request {request_id}: {', '.join(changes) or 'no change'}",
        )

    return run_operation(store, ctx, plan)
