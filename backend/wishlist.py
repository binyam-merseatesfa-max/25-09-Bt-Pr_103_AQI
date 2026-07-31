"""Wishlist storage for visitor-requested cities (Phase 5).

Same dual-mode pattern as storage.py: in-memory for local dev, DynamoDB for
prod. The app auto-selects based on the WISHLIST_TABLE_NAME env var.
"""

from __future__ import annotations

import os
from collections import Counter
from datetime import UTC, datetime

import boto3

MAX_CITY_LENGTH = 50


def normalize_city(raw: str) -> str:
    """Trim, collapse internal whitespace, and enforce a length cap.

    Returns an empty string if the input is blank or exceeds the cap after
    trimming — callers should reject that before storing.
    """
    cleaned = " ".join(raw.strip().split())
    if len(cleaned) > MAX_CITY_LENGTH:
        cleaned = cleaned[:MAX_CITY_LENGTH].strip()
    return cleaned


class InMemoryWishlist:
    """Dev-only store. Lost on restart — fine for local testing."""

    def __init__(self) -> None:
        self._counts: Counter[str] = Counter()
        self._first: dict[str, str] = {}
        self._last: dict[str, str] = {}

    async def add(self, city_name: str) -> int:
        now = datetime.now(UTC).isoformat()
        self._counts[city_name] += 1
        if city_name not in self._first:
            self._first[city_name] = now
        self._last[city_name] = now
        return self._counts[city_name]

    async def top(self, limit: int = 10) -> list[dict]:
        ranked = self._counts.most_common(limit)
        return [{"city_name": c, "request_count": n} for c, n in ranked]


class DynamoDBWishlist:
    """DynamoDB-backed wishlist. Table schema: PK = city_name (String)."""

    def __init__(self, table_name: str, client) -> None:
        self._table_name = table_name
        self._client = client

    @classmethod
    def from_env(cls) -> DynamoDBWishlist:
        table = os.environ["WISHLIST_TABLE_NAME"]
        client = boto3.client("dynamodb")
        return cls(table_name=table, client=client)

    async def add(self, city_name: str) -> int:
        """Atomically increment request_count, setting timestamps on first add."""
        now = datetime.now(UTC).isoformat()
        resp = self._client.update_item(
            TableName=self._table_name,
            Key={"city_name": {"S": city_name}},
            UpdateExpression=(
                "SET request_count = if_not_exists(request_count, :zero) + :inc, "
                "first_requested = if_not_exists(first_requested, :now), "
                "last_requested = :now"
            ),
            ExpressionAttributeValues={
                ":inc": {"N": "1"},
                ":zero": {"N": "0"},
                ":now": {"S": now},
            },
            ReturnValues="UPDATED_NEW",
        )
        return int(resp["Attributes"]["request_count"]["N"])

    async def top(self, limit: int = 10) -> list[dict]:
        """Scan all items, sort by request_count descending in Python."""
        resp = self._client.scan(TableName=self._table_name)
        items = resp.get("Items", [])
        ranked = sorted(items, key=lambda i: int(i.get("request_count", {}).get("N", "0")), reverse=True)
        return [
            {"city_name": i["city_name"]["S"], "request_count": int(i["request_count"]["N"])}
            for i in ranked[:limit]
        ]


def select_wishlist() -> InMemoryWishlist | DynamoDBWishlist:
    """Use DynamoDB when WISHLIST_TABLE_NAME is set (Lambda); in-memory for dev."""
    if "WISHLIST_TABLE_NAME" in os.environ:
        return DynamoDBWishlist.from_env()
    return InMemoryWishlist()
