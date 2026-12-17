"""Request context shared by mutating endpoints: demo actor and Idempotency-Key."""

from __future__ import annotations

import re
import uuid

from fastapi import Depends, Header
from fastapi.responses import JSONResponse

from app.errors import BadRequest, Forbidden, Unauthorized
from app.repo.dynamo import Store
from app.services.operations import Actor, OperationResult

_ACTOR_RE = re.compile(r"^(organizer|volunteer):([a-z0-9][a-z0-9-]{0,31})$")


def get_store() -> Store:
    return Store()


def get_actor(x_actor: str | None = Header(default=None)) -> Actor:
    """Demo persona, e.g. `organizer:demo` or `volunteer:v1`. Not real authentication."""
    if not x_actor:
        raise Unauthorized("Choose a demo persona: send X-Actor like organizer:demo or volunteer:v1.")
    match = _ACTOR_RE.match(x_actor.strip())
    if not match:
        raise Unauthorized(
            "X-Actor must look like organizer:<id> or volunteer:<id> (lowercase letters, digits, dashes).",
            code="ACTOR_INVALID",
        )
    return Actor(role=match.group(1), id=match.group(2))


def require_organizer(actor: Actor = Depends(get_actor)) -> Actor:
    if actor.role != "organizer":
        raise Forbidden("Only the organizer can do this.", code="ORGANIZER_ONLY")
    return actor


def get_idempotency_key(idempotency_key: str | None = Header(default=None)) -> str:
    """One UUID per intended action; reuse it only when retrying that same action."""
    if not idempotency_key:
        raise BadRequest("Send an Idempotency-Key header (a UUID) with every change.", code="IDEMPOTENCY_KEY_REQUIRED")
    try:
        return str(uuid.UUID(idempotency_key.strip()))
    except ValueError:
        raise BadRequest("Idempotency-Key must be a UUID.", code="IDEMPOTENCY_KEY_INVALID") from None


def respond(result: OperationResult) -> JSONResponse:
    headers = {"Idempotent-Replayed": "true"} if result.replayed else {}
    return JSONResponse(status_code=result.status_code, content=result.body, headers=headers)
