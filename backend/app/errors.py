"""One error envelope for every failure the API returns.

    {"error": {"code": "STALE_VERSION", "message": "...", "details": {...}}}

Validation errors are 422, missing records 404, state/stale/duplicate
conflicts 409, and transient AWS failures 503. A missing or malformed demo
actor is 401, the wrong role 403, a missing Idempotency-Key 400.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class DomainError(Exception):
    """Base class for business-rule failures raised by services."""

    status_code = 400
    code = "BAD_REQUEST"

    def __init__(self, message: str, *, code: str | None = None, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details or {}


class BadRequest(DomainError):
    status_code = 400
    code = "BAD_REQUEST"


class Unauthorized(DomainError):
    status_code = 401
    code = "ACTOR_REQUIRED"


class Forbidden(DomainError):
    status_code = 403
    code = "FORBIDDEN"


class NotFound(DomainError):
    status_code = 404
    code = "NOT_FOUND"


class Conflict(DomainError):
    status_code = 409
    code = "CONFLICT"


class ServiceUnavailable(DomainError):
    status_code = 503
    code = "SERVICE_UNAVAILABLE"


def _envelope(status: int, code: str, message: str, details: Any = None) -> JSONResponse:
    body: dict[str, Any] = {"error": {"code": code, "message": message}}
    if details:
        body["error"]["details"] = details
    return JSONResponse(status_code=status, content=body)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain(_: Request, exc: DomainError):
        return _envelope(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        fields = [
            {"field": ".".join(str(p) for p in err["loc"] if p != "body"), "message": err["msg"]}
            for err in exc.errors()
        ]
        return _envelope(422, "VALIDATION_ERROR", "Some fields are invalid.", {"fields": fields})

    from app.repo.dynamo import StoreUnavailable  # local import: repo depends on config only

    @app.exception_handler(StoreUnavailable)
    async def _store(_: Request, exc: StoreUnavailable):
        # Transient DynamoDB trouble on reads (writes are mapped in run_operation).
        return _envelope(503, "SERVICE_UNAVAILABLE", "The database is temporarily unavailable. Please try again.")

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception):
        # Never leak internals to the client; full traceback goes to CloudWatch Logs.
        logging.getLogger("warmchain").exception("unhandled error: %s", exc)
        return _envelope(500, "INTERNAL_ERROR", "Something went wrong on our side. Nothing was half-saved: changes are all-or-nothing.")

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        code = "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR"
        return _envelope(exc.status_code, code, str(exc.detail))
