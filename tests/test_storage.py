"""Offline tests for the DynamoDB storage layer using moto.

These never touch AWS — moto mocks the DynamoDB client in-memory. Run with the
default offline test set: pytest -m 'not api'.
"""

import pytest
from moto import mock_aws

from backend.storage import DynamoDBStorage

_TABLE = "test-cache"


@pytest.fixture
def storage(monkeypatch):
    """A DynamoDBStorage backed by moto's in-memory DynamoDB."""
    with mock_aws():
        import boto3

        client = boto3.client("dynamodb", region_name="eu-central-1")
        client.create_table(
            TableName=_TABLE,
            KeySchema=[{"AttributeName": "city_id", "KeyType": "HASH"}],
            AttributeDefinitions=[
                {"AttributeName": "city_id", "AttributeType": "S"}
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        yield DynamoDBStorage(table_name=_TABLE, client=client)


@pytest.mark.asyncio
async def test_get_returns_none_for_unknown_city(storage):
    assert await storage.get("bremen") is None


@pytest.mark.asyncio
async def test_put_then_get_roundtrip(storage):
    record = {
        "city_id": "bremen",
        "geo": {"name": "Bremen", "country": "Germany", "lat": 53.07, "lon": 8.80},
        "aqi_daily": [
            {
                "date": "2025-01-01",
                "aqi_max": 30,
                "aqi_avg": 25,
                "dominant_pollen": "birch_pollen",
                "dominant_pollen_value": 20.5,
                "has_pollen": True,
                "allergy_index": 22,
                "aqi_label": "Fair",
                "aqi_color": "#eab308",
            }
        ],
        "hit_count": 1,
        "last_refresh": "2025-01-01T00:00:00+00:00",
    }
    await storage.put("bremen", record)
    got = await storage.get("bremen")
    assert got is not None
    assert got["city_id"] == "bremen"
    assert got["geo"]["name"] == "Bremen"
    assert got["hit_count"] == 1
    daily = got["aqi_daily"][0]
    assert daily["aqi_max"] == 30
    assert daily["has_pollen"] is True
    assert daily["dominant_pollen_value"] == 20.5
    assert daily["aqi_color"] == "#eab308"


@pytest.mark.asyncio
async def test_increment_hit(storage):
    await storage.put("addis-ababa", {"city_id": "addis-ababa", "hit_count": 1})
    await storage.increment_hit("addis-ababa")
    got = await storage.get("addis-ababa")
    assert got["hit_count"] == 2

    await storage.increment_hit("addis-ababa")
    got = await storage.get("addis-ababa")
    assert got["hit_count"] == 3


@pytest.mark.asyncio
async def test_increment_hit_on_unstored_city_starts_at_one(storage):
    """increment_hit uses if_not_exists, so a missing item starts at 1."""
    await storage.increment_hit("lima")
    got = await storage.get("lima")
    assert got["hit_count"] == 1


@pytest.mark.asyncio
async def test_overwrite_on_second_put(storage):
    await storage.put("bremen", {"city_id": "bremen", "hit_count": 1})
    await storage.put("bremen", {"city_id": "bremen", "hit_count": 99})
    got = await storage.get("bremen")
    assert got["hit_count"] == 99


@pytest.mark.asyncio
async def test_none_values_preserved(storage):
    """Addis Ababa case: dominant_pollen is None — must survive the roundtrip."""
    record = {
        "city_id": "addis-ababa",
        "aqi_daily": [
            {
                "date": "2025-01-01",
                "dominant_pollen": None,
                "dominant_pollen_value": None,
                "has_pollen": False,
                "allergy_index": 33,
            }
        ],
    }
    await storage.put("addis-ababa", record)
    got = await storage.get("addis-ababa")
    daily = got["aqi_daily"][0]
    assert daily["dominant_pollen"] is None
    assert daily["dominant_pollen_value"] is None
    assert daily["has_pollen"] is False
    assert daily["allergy_index"] == 33
