"""WarmChain AI API.

The same FastAPI app runs locally (`uvicorn app.main:app`) and on AWS Lambda
behind API Gateway (`app.main.handler`, via Mangum).
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum

from app.config import APP_VERSION, get_settings
from app.errors import install_error_handlers
from app.routers import admin, ai, catalog, dashboard, donations, health, inventory, plans, requests, tasks

API_PREFIX = "/api/v1"


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="WarmChain AI",
        version=APP_VERSION,
        description="Winter-relief coordination: donations, shelter demand, "
        "allocation and volunteer deliveries with atomic DynamoDB writes.",
        docs_url=f"{API_PREFIX}/docs",
        openapi_url=f"{API_PREFIX}/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Content-Type", "Idempotency-Key", "X-Actor", "X-Demo-Key"],
        expose_headers=["Idempotent-Replayed"],
    )
    install_error_handlers(app)
    for module in (health, catalog, dashboard, ai, donations, inventory, requests, plans, tasks, admin):
        app.include_router(module.router, prefix=API_PREFIX)
    return app


app = create_app()

# Lambda entry point. lifespan="off": no startup hooks to run per cold start.
handler = Mangum(app, lifespan="off")
