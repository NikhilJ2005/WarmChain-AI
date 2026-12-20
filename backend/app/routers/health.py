from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.config import APP_VERSION, get_settings
from app.repo.dynamo import check_tables

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> JSONResponse:
    """Truthful health: real DynamoDB table status, honest AI configuration.

    Returns 200 when every table is ACTIVE, otherwise 503 with the reason.
    The model is not called here (it would cost money on every probe), so the
    AI section reports configuration only and says so.
    """
    settings = get_settings()
    tables = check_tables(settings)
    db_ok = all(t.ok for t in tables)
    body = {
        "status": "ok" if db_ok else "degraded",
        "version": APP_VERSION,
        "stage": settings.stage,
        "region": settings.region,
        "database": {
            "engine": "dynamodb",
            "endpoint": "local" if settings.dynamodb_endpoint_url else "aws",
            "ok": db_ok,
            "tables": {t.logical_name: {"name": t.table_name, "status": t.status} for t in tables},
        },
        "ai": {
            "provider": "bedrock",
            "configured": settings.bedrock_model_id is not None,
            "model_id": settings.bedrock_model_id,
            "checked": False,
            "fallback": settings.gemini_model if settings.gemini_api_key else None,
        },
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=body)
