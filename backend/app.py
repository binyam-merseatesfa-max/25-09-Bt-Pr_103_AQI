"""FastAPI application for the Air Quality Index service.

Endpoint:
    GET /api/aqi?city=bremen
    GET /api/aqi?city=addis-ababa

Returns a 5-day daily air-quality + allergy summary for a known city.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime

import httpx
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from backend.aggregation import aggregate_hourly_to_daily
from backend.cities import CITIES
from backend.openmeteo import fetch_hourly_air_quality
from backend.storage import DynamoDBStorage, InMemoryStorage, Storage
from backend.wishlist import (
    DynamoDBWishlist,
    InMemoryWishlist,
    normalize_city,
    select_wishlist,
)

app = FastAPI(title="Bt AirQualityIndex", version="1.3.0")


def _select_storage() -> Storage:
    """Use DynamoDB when DDB_TABLE_NAME is set (Lambda); in-memory for dev."""
    if "DDB_TABLE_NAME" in os.environ:
        return DynamoDBStorage.from_env()
    return InMemoryStorage()


_storage: Storage | None = None


def _get_storage() -> Storage:
    """Lazily initialize storage on first use, not at module import.

    Creating the boto3 DynamoDB client at import time crashes the entire
    module if AWS connectivity fails — killing even pure-static endpoints
    like /api/cities that never touch storage. Deferring to first call
    isolates storage errors to endpoints that actually need storage.
    """
    global _storage
    if _storage is None:
        _storage = _select_storage()
    return _storage


_wishlist: InMemoryWishlist | DynamoDBWishlist | None = None


def _get_wishlist() -> InMemoryWishlist | DynamoDBWishlist:
    """Lazily initialize wishlist storage on first use (same pattern as cache)."""
    global _wishlist
    if _wishlist is None:
        _wishlist = select_wishlist()
    return _wishlist

# Cache window: one refresh per city per 24h.
_CACHE_TTL_SECONDS = 24 * 60 * 60


def _is_fresh(record: dict, now: datetime) -> bool:
    last = record.get("last_refresh")
    if not last:
        return False
    try:
        last_dt = datetime.fromisoformat(last)
    except ValueError:
        return False
    if last_dt.tzinfo is None:
        last_dt = last_dt.replace(tzinfo=UTC)
    return (now - last_dt).total_seconds() < _CACHE_TTL_SECONDS


@app.get("/api/aqi")
async def get_aqi(city: str = Query(..., description="City slug, e.g. 'bremen'")):
    """Return the 5-day air quality + allergy summary for a city."""
    city_id = city.strip().lower()
    if city_id not in CITIES:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown city '{city}'. Known: {list(CITIES)}",
        )
    geo = CITIES[city_id]

    now = datetime.now(UTC)
    storage = _get_storage()
    cached = await storage.get(city_id)
    if cached and _is_fresh(cached, now):
        await storage.increment_hit(city_id)
        cached["hit_count"] = cached.get("hit_count", 0) + 1
        cached["served_from_cache"] = True
        return cached

    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            hourly = await fetch_hourly_air_quality(
                geo["latitude"], geo["longitude"], client
            )
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=502, detail=f"Upstream air-quality error: {exc}"
            ) from exc

    daily = aggregate_hourly_to_daily(hourly)

    record = {
        "city_id": city_id,
        "geo": geo,
        "aqi_daily": daily,
        "hit_count": 1,
        "last_refresh": now.isoformat(),
        "served_from_cache": False,
    }
    await storage.put(city_id, record)
    return record


class WishlistRequest(BaseModel):
    city: str


@app.post("/api/wishlist")
async def add_wishlist(req: WishlistRequest):
    """Add a visitor-requested city to the wishlist."""
    city = normalize_city(req.city)
    if not city:
        raise HTTPException(status_code=422, detail="City name is required.")
    count = await _get_wishlist().add(city)
    return {"city": city, "request_count": count}


@app.get("/api/wishlist")
async def get_wishlist():
    """Return the top requested cities."""
    return await _get_wishlist().top(10)


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.get("/api/cities")
async def list_cities():
    """List known cities for the frontend selector."""
    return {
        city_id: {
            "name": g["name"],
            "country": g["country"],
        }
        for city_id, g in CITIES.items()
    }
