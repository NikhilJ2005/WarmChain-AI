"""Demo reset: wipe the four tables and seed a clean, synthetic scenario.

Seeding goes through the same services as real users, so every seeded record
has an operation receipt and all balance invariants hold from the start.
Demo-only: not safe to run while other people are using the workspace.
"""

from __future__ import annotations

import uuid
from typing import Literal

from app.repo.dynamo import Store, TxWrite
from app.schemas import DonationConfirm, RequestCreate
from app.services.donations import confirm_donation
from app.services.operations import Actor, OperationContext, Planned, run_operation
from app.services.requests import create_request

Scenario = Literal["winter-night", "empty"]
SEED_ACTOR = Actor("organizer", "seed")

# The PDF's worked example (120 blankets vs 150 needed) plus a little variety.
DONATIONS = [
    {"collection_point": "central", "item_type": "blanket", "quantity": 120, "source_ref": "community centre drive"},
    {"collection_point": "north", "item_type": "jacket", "quantity": 25, "source_ref": "school collection"},
    {"collection_point": "north", "item_type": "sweater", "quantity": 18, "source_ref": "church donation box"},
]
REQUESTS = [
    {"shelter_id": "shelter-a", "item_type": "blanket", "requested_qty": 60, "priority": "urgent"},
    {"shelter_id": "shelter-b", "item_type": "blanket", "requested_qty": 40, "priority": "high"},
    {"shelter_id": "shelter-c", "item_type": "blanket", "requested_qty": 50, "priority": "normal"},
    {"shelter_id": "shelter-b", "item_type": "jacket", "requested_qty": 15, "priority": "high", "preferred_point": "north"},
]


def _ctx(action: str, payload: dict) -> OperationContext:
    return OperationContext(str(uuid.uuid4()), SEED_ACTOR, action, payload)


def reset_demo(store: Store, scenario: Scenario, requested_by: str) -> dict:
    deleted = {logical: store.delete_all(logical) for logical in ("tasks", "requests", "inventory", "operations")}

    lots = requests = 0
    if scenario == "winter-night":
        body = DonationConfirm(rows=DONATIONS)
        lots = len(confirm_donation(store, _ctx("donation.confirm", body.model_dump(mode="json")), body).body["lots"])
        for raw in REQUESTS:
            req = RequestCreate(**raw)
            create_request(store, _ctx("request.create", req.model_dump(mode="json")), req)
            requests += 1

    summary = {"scenario": scenario, "deleted": deleted, "seeded": {"lots": lots, "requests": requests}}
    # A receipt-only transaction records the reset itself in the (fresh) audit log.
    run_operation(
        store,
        _ctx("demo.reset", {"scenario": scenario}),
        lambda: Planned(writes=[], result=summary, entity_ids=[],
                        summary=f"Demo data reset to '{scenario}' by {requested_by}"),
    )
    return summary
