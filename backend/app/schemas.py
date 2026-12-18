"""Request and response models. Pydantic is the first line of validation:
anything that fails here never reaches DynamoDB.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from app.domain.catalog import (
    COLLECTION_POINTS,
    MAX_DONATION_ROWS,
    MAX_QUANTITY,
    SHELTERS,
    ItemType,
    Priority,
)

# Strict: rejects 1.5, "5" and true; only whole JSON integers pass.
Quantity = Annotated[StrictInt, Field(ge=1, le=MAX_QUANTITY)]
Version = Annotated[StrictInt, Field(ge=1)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _check_point(value: str | None) -> str | None:
    if value is not None and value not in COLLECTION_POINTS:
        raise ValueError(f"unknown collection point; expected one of {sorted(COLLECTION_POINTS)}")
    return value


# ---------- donations ----------


class DonationRow(_In):
    collection_point: str
    item_type: ItemType
    quantity: Quantity
    source_ref: str | None = Field(default=None, max_length=80)

    _point = field_validator("collection_point")(_check_point)


class DonationConfirm(_In):
    rows: list[DonationRow] = Field(min_length=1, max_length=MAX_DONATION_ROWS)


class Lot(BaseModel):
    lot_id: str
    collection_point: str
    item_type: ItemType
    accepted_qty: int
    available_qty: int
    reserved_qty: int
    delivered_qty: int
    source_ref: str | None = None
    version: int
    created_at: str


class DonationConfirmed(BaseModel):
    operation_id: str
    lots: list[Lot]


class StockTotals(BaseModel):
    accepted_qty: int = 0
    available_qty: int = 0
    reserved_qty: int = 0
    delivered_qty: int = 0


class InventoryView(BaseModel):
    lots: list[Lot]
    totals_by_item: dict[str, StockTotals]
    totals_by_point: dict[str, StockTotals]


# ---------- shelter requests ----------


class RequestCreate(_In):
    shelter_id: str
    item_type: ItemType
    requested_qty: Quantity
    priority: Priority
    preferred_point: str | None = None

    _point = field_validator("preferred_point")(_check_point)

    @field_validator("shelter_id")
    @classmethod
    def _known_shelter(cls, v: str) -> str:
        if v not in SHELTERS:
            raise ValueError(f"unknown shelter; expected one of {sorted(SHELTERS)}")
        return v


class RequestUpdate(_In):
    expected_version: Version
    requested_qty: Quantity | None = None
    priority: Priority | None = None

    @model_validator(mode="after")
    def _something_to_change(self) -> "RequestUpdate":
        if self.requested_qty is None and self.priority is None:
            raise ValueError("provide requested_qty and/or priority")
        return self


class ShelterRequest(BaseModel):
    request_id: str
    shelter_id: str
    shelter_name: str
    item_type: ItemType
    requested_qty: int
    reserved_qty: int
    delivered_qty: int
    remaining_need: int
    priority: Priority
    preferred_point: str | None = None
    version: int
    created_at: str
    updated_at: str


class RequestList(BaseModel):
    requests: list[ShelterRequest]


# ---------- catalog ----------


class Catalog(BaseModel):
    item_types: list[str]
    priorities: list[str]
    collection_points: dict[str, str]
    shelters: dict[str, str]
    max_quantity: int
    max_donation_rows: int


# ---------- planning & approval ----------


class PlanLineView(BaseModel):
    request_id: str
    shelter_id: str
    shelter_name: str
    priority: Priority
    lot_id: str
    item_type: ItemType
    quantity: int
    collection_point: str
    from_preferred_point: bool | None
    request_version: int
    lot_version: int


class ShortageView(BaseModel):
    request_id: str
    shelter_id: str
    shelter_name: str
    priority: Priority
    item_type: ItemType
    unmet_qty: int


class ItemSummaryView(BaseModel):
    available: int
    needed: int
    planned: int
    unmet: int


class PlanView(BaseModel):
    """Ephemeral proposal computed from current records. Nothing is written."""

    lines: list[PlanLineView]
    shortages: list[ShortageView]
    planned_units: int
    unmet_units: int
    by_item: dict[str, ItemSummaryView]
    generated_at: str


class PlanRequest(_In):
    item_type: ItemType | None = None


class ApproveLine(_In):
    lot_id: str = Field(pattern=r"^LOT-[0-9A-F]{10}$")
    request_id: str = Field(pattern=r"^REQ-[0-9A-F]{10}$")
    quantity: Quantity
    expected_request_version: Version


# ---------- tasks ----------


TaskStatus = Literal["OPEN", "CLAIMED", "COLLECTED", "DELIVERED", "CANCELLED"]


class Task(BaseModel):
    task_id: str
    status: TaskStatus
    lot_id: str
    request_id: str
    item_type: ItemType
    quantity: int
    collection_point: str
    shelter_id: str
    shelter_name: str
    volunteer_id: str | None = None
    version: int
    created_at: str
    updated_at: str


class TaskList(BaseModel):
    tasks: list[Task]


class ApprovalResult(BaseModel):
    operation_id: str
    task: Task
    lot: Lot
    request: ShelterRequest


class TaskTransition(_In):
    expected_version: Version


class TaskCancel(_In):
    expected_version: Version
    reason: str | None = Field(default=None, max_length=120)


class TaskRedirect(_In):
    expected_version: Version
    new_request_id: str = Field(pattern=r"^REQ-[0-9A-F]{10}$")
    expected_new_request_version: Version


class TaskChangeResult(BaseModel):
    operation_id: str
    task: Task
    lot: Lot | None = None
    request: ShelterRequest | None = None
    previous_request: ShelterRequest | None = None


class IntegrityReport(BaseModel):
    ok: bool
    violations: list[str]
    lots: int
    requests: int
    tasks: int
    tasks_by_status: dict[str, int]
    checked_at: str


# ---------- dashboard & audit ----------


class DemandTotals(BaseModel):
    requested_qty: int = 0
    reserved_qty: int = 0
    delivered_qty: int = 0
    remaining_need: int = 0
    open_requests: int = 0  # requests with remaining_need > 0


class ItemOverview(BaseModel):
    stock: StockTotals
    demand: DemandTotals
    short_after_plan: int  # what the allocator could not cover from current available stock


class AuditEntry(BaseModel):
    operation_id: str
    created_at: str
    actor: str
    actor_role: str
    action: str
    summary: str
    entity_ids: list[str]
    status_code: int


class DashboardView(BaseModel):
    items: dict[str, ItemOverview]
    tasks_by_status: dict[str, int]
    units_in_transit: int  # CLAIMED + COLLECTED task units
    integrity_ok: bool
    integrity_violations: list[str]
    recent_activity: list[AuditEntry]
    generated_at: str


class AuditPage(BaseModel):
    entries: list[AuditEntry]
    total: int
    offset: int
    limit: int
    actions: list[str]  # distinct actions, for the filter dropdown
