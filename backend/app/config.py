"""Runtime configuration, read once from environment variables.

Nothing here is secret: AWS credentials come from the standard AWS chain
(a named profile locally, the function's IAM role on Lambda).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

APP_VERSION = "0.1.0"


@dataclass(frozen=True)
class TableNames:
    inventory: str
    requests: str
    tasks: str
    operations: str

    def as_dict(self) -> dict[str, str]:
        return {
            "inventory": self.inventory,
            "requests": self.requests,
            "tasks": self.tasks,
            "operations": self.operations,
        }


@dataclass(frozen=True)
class Settings:
    region: str
    stage: str
    tables: TableNames
    dynamodb_endpoint_url: str | None
    bedrock_model_id: str | None
    cors_origins: tuple[str, ...]
    demo_reset_key: str | None  # reset is disabled unless a key of 12+ characters is configured
    gemini_api_key: str | None  # optional fallback AI provider when Bedrock is unavailable
    gemini_model: str


def _table(env_name: str, prefix: str, suffix: str) -> str:
    return os.environ.get(env_name) or f"{prefix}{suffix}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    stage = os.environ.get("APP_STAGE", "dev")
    prefix = os.environ.get("TABLE_PREFIX", f"warmchain-{stage}-")
    origins = os.environ.get("CORS_ORIGINS", "*")
    return Settings(
        region=os.environ.get("AWS_REGION", "ap-southeast-2"),
        stage=stage,
        tables=TableNames(
            inventory=_table("TABLE_INVENTORY", prefix, "inventory"),
            requests=_table("TABLE_REQUESTS", prefix, "requests"),
            tasks=_table("TABLE_TASKS", prefix, "tasks"),
            operations=_table("TABLE_OPERATIONS", prefix, "operations"),
        ),
        dynamodb_endpoint_url=os.environ.get("DYNAMODB_ENDPOINT_URL") or None,
        bedrock_model_id=os.environ.get("BEDROCK_MODEL_ID") or None,
        cors_origins=tuple(o.strip() for o in origins.split(",") if o.strip()),
        demo_reset_key=os.environ.get("DEMO_RESET_KEY") or None,
        gemini_api_key=os.environ.get("GEMINI_API_KEY") or None,
        gemini_model=os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash",
    )
