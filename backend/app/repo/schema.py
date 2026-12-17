"""Table key schema, mirrored from template.yaml (a unit test checks they agree).

Used to create identical tables in tests (moto) and for local development
against DynamoDB Local; real AWS tables are created only by `sam deploy`.
"""

from __future__ import annotations

TABLE_KEYS: dict[str, str] = {
    "inventory": "lot_id",
    "requests": "request_id",
    "tasks": "task_id",
    "operations": "operation_id",
}

TASKS_STATUS_INDEX = "status-index"


def create_tables(client, table_names: dict[str, str], only: set[str] | None = None) -> None:
    """Create the tables (all four, or just `only`) with a boto3 DynamoDB client."""
    for logical, key in TABLE_KEYS.items():
        if only is not None and logical not in only:
            continue
        kwargs: dict = dict(
            TableName=table_names[logical],
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": key, "AttributeType": "S"}],
            KeySchema=[{"AttributeName": key, "KeyType": "HASH"}],
        )
        if logical == "tasks":
            kwargs["AttributeDefinitions"] += [
                {"AttributeName": "status", "AttributeType": "S"},
                {"AttributeName": "created_at", "AttributeType": "S"},
            ]
            kwargs["GlobalSecondaryIndexes"] = [
                {
                    "IndexName": TASKS_STATUS_INDEX,
                    "KeySchema": [
                        {"AttributeName": "status", "KeyType": "HASH"},
                        {"AttributeName": "created_at", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ]
        client.create_table(**kwargs)
