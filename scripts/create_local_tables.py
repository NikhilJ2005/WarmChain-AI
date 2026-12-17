"""Create the four WarmChain tables on a local DynamoDB endpoint.

For offline development only. Real AWS tables are created by `sam deploy`;
this script refuses to run without DYNAMODB_ENDPOINT_URL so it can never
touch your AWS account.

    DYNAMODB_ENDPOINT_URL=http://localhost:8001 python scripts/create_local_tables.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.config import get_settings  # noqa: E402
from app.repo.dynamo import dynamodb_client  # noqa: E402
from app.repo.schema import create_tables  # noqa: E402


def main() -> int:
    if not os.environ.get("DYNAMODB_ENDPOINT_URL"):
        print("Refusing to run: set DYNAMODB_ENDPOINT_URL to a local endpoint.", file=sys.stderr)
        return 2
    client = dynamodb_client()
    names = get_settings().tables.as_dict()
    existing = set(client.list_tables()["TableNames"])
    missing = {k: v for k, v in names.items() if v not in existing}
    create_tables(client, names, only=set(missing))
    for logical, name in names.items():
        print(f"{logical:<11} {name}  {'created' if logical in missing else 'exists'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
