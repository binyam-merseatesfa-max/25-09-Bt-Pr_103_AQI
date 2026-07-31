"""Storage interface for cached air-quality records.

Phase 1: in-memory dict (dev). Phase 4: a DynamoDB-backed implementation swaps
in behind the same protocol — the FastAPI app never knows which one it has.
"""

from __future__ import annotations

import os
from typing import Protocol

import boto3


class Storage(Protocol):
    async def get(self, city_id: str) -> dict | None: ...
    async def put(self, city_id: str, record: dict) -> None: ...
    async def increment_hit(self, city_id: str) -> None: ...


class InMemoryStorage:
    """Dev-only store. Lost on restart — fine for local testing."""

    def __init__(self) -> None:
        self._data: dict[str, dict] = {}
        self._hits: dict[str, int] = {}

    async def get(self, city_id: str) -> dict | None:
        return self._data.get(city_id)

    async def put(self, city_id: str, record: dict) -> None:
        self._data[city_id] = record

    async def increment_hit(self, city_id: str) -> None:
        self._hits[city_id] = self._hits.get(city_id, 0) + 1


class DynamoDBStorage:
    """DynamoDB-backed cache. Matches the Storage protocol so app.py is agnostic.

    Table schema (provisioned by Terraform): PK = city_id (String).
    Each item stores the full API record plus a hit_count counter.
    """

    def __init__(self, table_name: str, client) -> None:
        self._table_name = table_name
        self._client = client

    @classmethod
    def from_env(cls) -> DynamoDBStorage:
        """Build a storage instance from the DDB_TABLE_NAME env var."""
        table = os.environ["DDB_TABLE_NAME"]
        client = boto3.client("dynamodb")
        return cls(table_name=table, client=client)

    async def get(self, city_id: str) -> dict | None:
        resp = self._client.get_item(
            TableName=self._table_name,
            Key={"city_id": {"S": city_id}},
        )
        item = resp.get("Item")
        if not item:
            return None
        return {k: _deserialize(v) for k, v in item.items()}

    async def put(self, city_id: str, record: dict) -> None:
        item = {k: _serialize(v) for k, v in {**record, "city_id": city_id}.items()}
        self._client.put_item(
            TableName=self._table_name,
            Item=item,
        )

    async def increment_hit(self, city_id: str) -> None:
        """Atomically bump hit_count for a cached city."""
        self._client.update_item(
            TableName=self._table_name,
            Key={"city_id": {"S": city_id}},
            UpdateExpression="SET hit_count = if_not_exists(hit_count, :zero) + :inc",
            ExpressionAttributeValues={":inc": {"N": "1"}, ":zero": {"N": "0"}},
        )


def _serialize(value):
    """Python value -> DynamoDB AttributeValue (recursive)."""
    if isinstance(value, bool):
        return {"BOOL": value}
    if isinstance(value, int):
        return {"N": str(value)}
    if isinstance(value, float):
        return {"N": repr(value)}
    if value is None:
        return {"NULL": True}
    if isinstance(value, str):
        return {"S": value}
    if isinstance(value, (list, tuple)):
        return {"L": [_serialize(v) for v in value]}
    if isinstance(value, dict):
        return {"M": {k: _serialize(v) for k, v in value.items()}}
    raise TypeError(f"Cannot serialize {type(value)} to DynamoDB")


def _deserialize(attr):
    """DynamoDB AttributeValue -> Python value (recursive)."""
    if "S" in attr:
        return attr["S"]
    if "N" in attr:
        s = attr["N"]
        return float(s) if "." in s or "e" in s.lower() else int(s)
    if "BOOL" in attr:
        return attr["BOOL"]
    if "NULL" in attr:
        return None
    if "L" in attr:
        return [_deserialize(v) for v in attr["L"]]
    if "M" in attr:
        return {k: _deserialize(v) for k, v in attr["M"].items()}
    raise TypeError(f"Cannot deserialize AttributeValue: {attr}")
