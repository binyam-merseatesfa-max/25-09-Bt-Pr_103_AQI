"""Offline tests for the wishlist storage layer using moto.

These never touch AWS — moto mocks the DynamoDB client in-memory. Run with the
default offline test set: pytest -m 'not api'.
"""

import pytest
from moto import mock_aws

from backend.wishlist import (
    MAX_CITY_LENGTH,
    DynamoDBWishlist,
    InMemoryWishlist,
    normalize_city,
)

_TABLE = "test-wishlist"


# ---- normalize_city -------------------------------------------------------

def test_normalize_trims_and_collapses_whitespace():
    assert normalize_city("  Paris   France  ") == "Paris France"


def test_normalize_empty_returns_empty():
    assert normalize_city("   ") == ""


def test_normalize_truncates_to_max_length():
    long = "A" * (MAX_CITY_LENGTH + 10)
    result = normalize_city(long)
    assert len(result) == MAX_CITY_LENGTH


def test_normalize_short_unchanged():
    assert normalize_city("Bremen") == "Bremen"


# ---- InMemoryWishlist -----------------------------------------------------

@pytest.mark.asyncio
async def test_inmemory_add_returns_count():
    wl = InMemoryWishlist()
    assert await wl.add("Paris") == 1
    assert await wl.add("Paris") == 2
    assert await wl.add("Tokyo") == 1


@pytest.mark.asyncio
async def test_inmemory_top_sorted_by_count():
    wl = InMemoryWishlist()
    await wl.add("Paris")
    await wl.add("Paris")
    await wl.add("Tokyo")
    await wl.add("Berlin")
    await wl.add("Berlin")
    await wl.add("Berlin")
    top = await wl.top(10)
    assert top[0]["city_name"] == "Berlin"
    assert top[0]["request_count"] == 3
    assert top[1]["city_name"] == "Paris"
    assert top[1]["request_count"] == 2
    assert top[2]["city_name"] == "Tokyo"
    assert top[2]["request_count"] == 1


@pytest.mark.asyncio
async def test_inmemory_top_respects_limit():
    wl = InMemoryWishlist()
    for c in ["A", "B", "C", "D", "E"]:
        await wl.add(c)
    top = await wl.top(2)
    assert len(top) == 2


@pytest.mark.asyncio
async def test_inmemory_top_empty():
    wl = InMemoryWishlist()
    assert await wl.top(10) == []


# ---- DynamoDBWishlist -----------------------------------------------------

@pytest.fixture
def ddb_wishlist(monkeypatch):
    """A DynamoDBWishlist backed by moto's in-memory DynamoDB."""
    with mock_aws():
        import boto3

        client = boto3.client("dynamodb", region_name="eu-central-1")
        client.create_table(
            TableName=_TABLE,
            KeySchema=[{"AttributeName": "city_name", "KeyType": "HASH"}],
            AttributeDefinitions=[
                {"AttributeName": "city_name", "AttributeType": "S"}
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        yield DynamoDBWishlist(table_name=_TABLE, client=client)


@pytest.mark.asyncio
async def test_ddb_add_returns_count(ddb_wishlist):
    assert await ddb_wishlist.add("Paris") == 1
    assert await ddb_wishlist.add("Paris") == 2
    assert await ddb_wishlist.add("Tokyo") == 1


@pytest.mark.asyncio
async def test_ddb_top_sorted_by_count(ddb_wishlist):
    await ddb_wishlist.add("Paris")
    await ddb_wishlist.add("Paris")
    await ddb_wishlist.add("Tokyo")
    await ddb_wishlist.add("Berlin")
    await ddb_wishlist.add("Berlin")
    await ddb_wishlist.add("Berlin")
    top = await ddb_wishlist.top(10)
    assert top[0]["city_name"] == "Berlin"
    assert top[0]["request_count"] == 3
    assert top[1]["city_name"] == "Paris"
    assert top[1]["request_count"] == 2
    assert top[2]["city_name"] == "Tokyo"
    assert top[2]["request_count"] == 1


@pytest.mark.asyncio
async def test_ddb_top_respects_limit(ddb_wishlist):
    for c in ["A", "B", "C", "D", "E"]:
        await ddb_wishlist.add(c)
    top = await ddb_wishlist.top(2)
    assert len(top) == 2


@pytest.mark.asyncio
async def test_ddb_top_empty(ddb_wishlist):
    assert await ddb_wishlist.top(10) == []
