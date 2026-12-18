"""Volunteer task lifecycle. Every transition is one guarded transaction + receipt.

    OPEN --claim--> CLAIMED --collect--> COLLECTED --deliver--> DELIVERED
      ^               |  release (own claim, before pickup)
      +---------------+
    OPEN | CLAIMED --cancel (organizer)--> CANCELLED      (stock released)
    CLAIMED | COLLECTED --redirect (organizer)--> same status, other shelter

Claiming never touches stock: the units were reserved at approval. Only
deliver, cancel and redirect move counters, always together with the task.
"""

from __future__ import annotations

from typing import Any, Callable

from app.domain.catalog import SHELTERS
from app.errors import Conflict, Forbidden, NotFound
from app.repo.dynamo import Store, TxWrite, to_attr
from app.schemas import Lot, TaskCancel, TaskRedirect, TaskTransition
from app.services.operations import Actor, OperationContext, OperationResult, Planned, now_iso, run_operation, units
from app.services.requests import to_view as request_view
from app.services.tasks import to_task


def _load_task(store: Store, task_id: str) -> dict[str, Any]:
    task = store.get("tasks", {"task_id": task_id})
    if not task:
        raise NotFound(f"Task {task_id} does not exist.", code="TASK_NOT_FOUND")
    return task


def _require_version(task: dict, expected: int) -> None:
    if task["version"] != expected:
        raise Conflict(
            "This task changed since you loaded it. Refresh to see its current state.",
            code="STALE_VERSION",
            details={"expected_version": expected, "current_version": task["version"], "status": task["status"]},
        )


def _require_status(task: dict, allowed: set[str], action: str) -> None:
    if task["status"] not in allowed:
        raise Conflict(
            f"Cannot {action} a task that is {task['status']}.",
            code="INVALID_TRANSITION",
            details={"status": task["status"], "allowed_from": sorted(allowed)},
        )


def _require_assignee_or_organizer(task: dict, actor: Actor, action: str) -> None:
    if actor.role == "organizer":
        return
    if task.get("volunteer_id") != actor.id:
        raise Forbidden(f"Only the volunteer who claimed this task (or the organizer) can {action} it.", code="NOT_ASSIGNEE")


def _task_write(
    store: Store,
    task: dict,
    expected_version: int,
    allowed_from: set[str],
    set_expr: str,
    values: dict[str, Any],
    *,
    extra_condition: str = "",
    remove: str = "",
) -> TxWrite:
    statuses = sorted(allowed_from)
    status_placeholders = {f":from{i}": s for i, s in enumerate(statuses)}
    condition = f"#st IN ({', '.join(status_placeholders)}) AND version = :ev"
    if extra_condition:
        condition += f" AND {extra_condition}"
    expr = f"SET {set_expr}, version = version + :one, updated_at = :ts"
    if remove:
        expr += f" REMOVE {remove}"
    return TxWrite(
        item={
            "Update": {
                "TableName": store.table("tasks"),
                "Key": {"task_id": {"S": task["task_id"]}},
                "UpdateExpression": expr,
                "ConditionExpression": condition,
                "ExpressionAttributeNames": {"#st": "status"},
                "ExpressionAttributeValues": {
                    k: to_attr(v) for k, v in {**values, **status_placeholders, ":ev": expected_version, ":one": 1}.items()
                },
            }
        },
        conflict_code="TASK_CHANGED",
        conflict_message="Someone else changed this task at the same moment. Refresh and try again.",
    )


def _counter_write(store: Store, logical: str, key: dict, set_expr: str, q: int, ts: str, guard: str,
                   code: str, message: str, extra_values: dict | None = None) -> TxWrite:
    return TxWrite(
        item={
            "Update": {
                "TableName": store.table(logical),
                "Key": {k: {"S": v} for k, v in key.items()},
                "UpdateExpression": f"SET {set_expr}, version = version + :one, updated_at = :ts",
                "ConditionExpression": guard,
                "ExpressionAttributeValues": {
                    k: to_attr(v) for k, v in {":q": q, ":one": 1, ":ts": ts, **(extra_values or {})}.items()
                },
            }
        },
        conflict_code=code,
        conflict_message=message,
    )


def _result(ctx: OperationContext, task: dict, *, lot: dict | None = None, request: dict | None = None,
            previous_request: dict | None = None) -> dict:
    out: dict[str, Any] = {"operation_id": ctx.operation_id, "task": to_task(task).model_dump(mode="json")}
    if lot is not None:
        out["lot"] = Lot(**{k: v for k, v in lot.items() if k in Lot.model_fields}).model_dump(mode="json")
    if request is not None:
        out["request"] = request_view(request).model_dump(mode="json")
    if previous_request is not None:
        out["previous_request"] = request_view(previous_request).model_dump(mode="json")
    return out


def _run(store: Store, ctx: OperationContext, plan: Callable[[], Planned]) -> OperationResult:
    return run_operation(store, ctx, plan)


# ---------------------------------------------------------------- transitions


def claim(store: Store, ctx: OperationContext, task_id: str, body: TaskTransition) -> OperationResult:
    if ctx.actor.role != "volunteer":
        raise Forbidden("Only volunteers claim tasks. Switch to a volunteer persona.", code="VOLUNTEER_ONLY")

    def plan() -> Planned:
        task = _load_task(store, task_id)
        if task["status"] != "OPEN":
            who = task.get("volunteer_id")
            raise Conflict(
                f"Already taken: this task is {task['status']}" + (f" by {who}." if who else "."),
                code="TASK_ALREADY_CLAIMED",
                details={"status": task["status"], "volunteer_id": who},
            )
        _require_version(task, body.expected_version)
        ts = now_iso()
        write = _task_write(
            store, task, body.expected_version, {"OPEN"},
            "#st = :to, volunteer_id = :v, claimed_at = :ts", {":to": "CLAIMED", ":v": ctx.actor.id, ":ts": ts},
            extra_condition="attribute_not_exists(volunteer_id)",
        )
        # The race loser lands here: the condition fails because the winner committed first.
        write = TxWrite(write.item, "TASK_ALREADY_CLAIMED", "Another volunteer claimed this task first.")
        new = {**task, "status": "CLAIMED", "volunteer_id": ctx.actor.id, "version": task["version"] + 1, "updated_at": ts}
        return Planned([write], _result(ctx, new), [task_id], f"{ctx.actor} claimed {task_id}")

    return _run(store, ctx, plan)


def release(store: Store, ctx: OperationContext, task_id: str, body: TaskTransition) -> OperationResult:
    def plan() -> Planned:
        task = _load_task(store, task_id)
        _require_status(task, {"CLAIMED"}, "release")
        if ctx.actor.role != "volunteer" or task.get("volunteer_id") != ctx.actor.id:
            raise Forbidden("Only the volunteer who claimed this task can release it.", code="NOT_ASSIGNEE")
        _require_version(task, body.expected_version)
        ts = now_iso()
        write = _task_write(
            store, task, body.expected_version, {"CLAIMED"}, "#st = :to", {":to": "OPEN", ":v": ctx.actor.id, ":ts": ts},
            extra_condition="volunteer_id = :v", remove="volunteer_id, claimed_at",
        )
        new = {**task, "status": "OPEN", "version": task["version"] + 1, "updated_at": ts}
        new.pop("volunteer_id", None)
        return Planned([write], _result(ctx, new), [task_id], f"{ctx.actor} released {task_id}")

    return _run(store, ctx, plan)


def collect(store: Store, ctx: OperationContext, task_id: str, body: TaskTransition) -> OperationResult:
    def plan() -> Planned:
        task = _load_task(store, task_id)
        _require_status(task, {"CLAIMED"}, "collect")
        _require_assignee_or_organizer(task, ctx.actor, "collect")
        _require_version(task, body.expected_version)
        ts = now_iso()
        write = _task_write(store, task, body.expected_version, {"CLAIMED"},
                            "#st = :to, collected_at = :ts", {":to": "COLLECTED", ":ts": ts})
        new = {**task, "status": "COLLECTED", "version": task["version"] + 1, "updated_at": ts}
        return Planned([write], _result(ctx, new), [task_id], f"{ctx.actor} collected {task_id}")

    return _run(store, ctx, plan)


def deliver(store: Store, ctx: OperationContext, task_id: str, body: TaskTransition) -> OperationResult:
    def plan() -> Planned:
        task = _load_task(store, task_id)
        _require_status(task, {"COLLECTED"}, "deliver")
        _require_assignee_or_organizer(task, ctx.actor, "deliver")
        _require_version(task, body.expected_version)
        lot = store.get("inventory", {"lot_id": task["lot_id"]})
        req = store.get("requests", {"request_id": task["request_id"]})
        if not lot or not req:
            raise NotFound("The task's lot or request no longer exists.", code="TASK_REFERENCE_MISSING")
        q, ts = task["quantity"], now_iso()
        move = "reserved_qty = reserved_qty - :q, delivered_qty = delivered_qty + :q"
        writes = [
            _task_write(store, task, body.expected_version, {"COLLECTED"},
                        "#st = :to, delivered_at = :ts", {":to": "DELIVERED", ":ts": ts}),
            _counter_write(store, "inventory", {"lot_id": lot["lot_id"]}, move, q, ts, "reserved_qty >= :q",
                           "BALANCE_MISMATCH", "The lot's reserved units do not cover this delivery."),
            _counter_write(store, "requests", {"request_id": req["request_id"]}, move, q, ts, "reserved_qty >= :q",
                           "BALANCE_MISMATCH", "The request's reserved units do not cover this delivery."),
        ]
        new_task = {**task, "status": "DELIVERED", "version": task["version"] + 1, "updated_at": ts}
        new_lot = {**lot, "reserved_qty": lot["reserved_qty"] - q, "delivered_qty": lot["delivered_qty"] + q, "version": lot["version"] + 1}
        new_req = {**req, "reserved_qty": req["reserved_qty"] - q, "delivered_qty": req["delivered_qty"] + q,
                   "version": req["version"] + 1, "updated_at": ts}
        shelter = SHELTERS.get(task["shelter_id"], task["shelter_id"])
        return Planned(writes, _result(ctx, new_task, lot=new_lot, request=new_req),
                       [task_id, lot["lot_id"], req["request_id"]],
                       f"{ctx.actor} delivered {units(q, task['item_type'])} to {shelter} ({task_id})")

    return _run(store, ctx, plan)


def cancel(store: Store, ctx: OperationContext, task_id: str, body: TaskCancel) -> OperationResult:
    if ctx.actor.role != "organizer":
        raise Forbidden("Only the organizer can cancel tasks.", code="ORGANIZER_ONLY")

    def plan() -> Planned:
        task = _load_task(store, task_id)
        if task["status"] == "COLLECTED":
            raise Conflict(
                "The goods are already collected. Deliver them, or redirect the task to another shelter.",
                code="ALREADY_COLLECTED",
            )
        _require_status(task, {"OPEN", "CLAIMED"}, "cancel")
        _require_version(task, body.expected_version)
        lot = store.get("inventory", {"lot_id": task["lot_id"]})
        req = store.get("requests", {"request_id": task["request_id"]})
        if not lot or not req:
            raise NotFound("The task's lot or request no longer exists.", code="TASK_REFERENCE_MISSING")
        q, ts = task["quantity"], now_iso()
        writes = [
            _task_write(store, task, body.expected_version, {"OPEN", "CLAIMED"},
                        "#st = :to, cancelled_at = :ts, cancel_reason = :r",
                        {":to": "CANCELLED", ":ts": ts, ":r": body.reason or "cancelled by organizer"}),
            _counter_write(store, "inventory", {"lot_id": lot["lot_id"]},
                           "available_qty = available_qty + :q, reserved_qty = reserved_qty - :q", q, ts,
                           "reserved_qty >= :q", "BALANCE_MISMATCH", "The lot's reserved units do not cover this task."),
            _counter_write(store, "requests", {"request_id": req["request_id"]},
                           "reserved_qty = reserved_qty - :q", q, ts,
                           "reserved_qty >= :q", "BALANCE_MISMATCH", "The request's reserved units do not cover this task."),
        ]
        new_task = {**task, "status": "CANCELLED", "version": task["version"] + 1, "updated_at": ts}
        new_lot = {**lot, "available_qty": lot["available_qty"] + q, "reserved_qty": lot["reserved_qty"] - q, "version": lot["version"] + 1}
        new_req = {**req, "reserved_qty": req["reserved_qty"] - q, "version": req["version"] + 1, "updated_at": ts}
        return Planned(writes, _result(ctx, new_task, lot=new_lot, request=new_req),
                       [task_id, lot["lot_id"], req["request_id"]],
                       f"{ctx.actor} cancelled {task_id}; {units(q, task['item_type'])} back in stock")

    return _run(store, ctx, plan)


def redirect(store: Store, ctx: OperationContext, task_id: str, body: TaskRedirect) -> OperationResult:
    """Move an in-flight task's reservation to another shelter's request (same item)."""
    if ctx.actor.role != "organizer":
        raise Forbidden("Only the organizer can redirect tasks.", code="ORGANIZER_ONLY")

    def plan() -> Planned:
        task = _load_task(store, task_id)
        _require_status(task, {"CLAIMED", "COLLECTED"}, "redirect")
        _require_version(task, body.expected_version)
        if body.new_request_id == task["request_id"]:
            raise Conflict("The task already goes to this request.", code="SAME_REQUEST")
        old = store.get("requests", {"request_id": task["request_id"]})
        new = store.get("requests", {"request_id": body.new_request_id})
        if not old or not new:
            raise NotFound("Request not found.", code="REQUEST_NOT_FOUND")
        if new["item_type"] != task["item_type"]:
            raise Conflict(f"That shelter's request is for {new['item_type']}, not {task['item_type']}.", code="ITEM_MISMATCH")
        if new["version"] != body.expected_new_request_version:
            raise Conflict("The target request changed since you loaded it. Refresh and try again.", code="STALE_VERSION")
        q, ts = task["quantity"], now_iso()
        remaining = new["requested_qty"] - new["reserved_qty"] - new["delivered_qty"]
        if remaining < q:
            raise Conflict(f"That shelter only still needs {remaining}; this task carries {q}.", code="EXCEEDS_NEED",
                           details={"remaining_need": remaining, "task_quantity": q})
        new_shelter = new["shelter_id"]
        writes = [
            _task_write(store, task, body.expected_version, {"CLAIMED", "COLLECTED"},
                        "request_id = :nr, shelter_id = :ns, redirected_from = :or, redirected_at = :ts",
                        {":nr": new["request_id"], ":ns": new_shelter, ":or": old["request_id"], ":ts": ts},
                        extra_condition="request_id = :or"),
            _counter_write(store, "requests", {"request_id": old["request_id"]}, "reserved_qty = reserved_qty - :q",
                           q, ts, "reserved_qty >= :q", "BALANCE_MISMATCH", "The original request's reservation changed."),
            _counter_write(store, "requests", {"request_id": new["request_id"]}, "reserved_qty = reserved_qty + :q",
                           q, ts, "version = :nev", "STALE_VERSION", "The target request changed while redirecting.",
                           {":nev": body.expected_new_request_version}),
        ]
        new_task = {**task, "request_id": new["request_id"], "shelter_id": new_shelter, "version": task["version"] + 1, "updated_at": ts}
        old_after = {**old, "reserved_qty": old["reserved_qty"] - q, "version": old["version"] + 1, "updated_at": ts}
        new_after = {**new, "reserved_qty": new["reserved_qty"] + q, "version": new["version"] + 1, "updated_at": ts}
        return Planned(
            writes, _result(ctx, new_task, request=new_after, previous_request=old_after),
            [task_id, old["request_id"], new["request_id"]],
            f"{ctx.actor} redirected {task_id} ({units(q, task['item_type'])}) from "
            f"{SHELTERS.get(old['shelter_id'])} to {SHELTERS.get(new_shelter)}",
        )

    return _run(store, ctx, plan)
