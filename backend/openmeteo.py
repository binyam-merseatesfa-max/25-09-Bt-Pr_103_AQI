"""Open-Meteo client: fetch hourly air quality + pollen for a coordinate.

Pure data fetching over httpx. No aggregation logic here — that lives in
aggregation.py and stays unit-testable without network calls.
"""

from __future__ import annotations

import httpx

from backend.aggregation import POLLEN_TYPES

GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
AQ_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

# 5-day window: 2 past days + 3 forecast days
PAST_DAYS = 2
FORECAST_DAYS = 3


async def fetch_hourly_air_quality(
    latitude: float,
    longitude: float,
    client: httpx.AsyncClient,
) -> dict:
    """Fetch hourly European AQI + pollen for the 5-day window.

    Returns the raw 'hourly' dict from Open-Meteo:
        {time: [...], european_aqi: [...], <pollen>: [...], ...}
    """
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": ",".join(["european_aqi", *POLLEN_TYPES]),
        "timezone": "auto",
        "past_days": PAST_DAYS,
        "forecast_days": FORECAST_DAYS,
    }
    resp = await client.get(AQ_URL, params=params)
    resp.raise_for_status()
    data = resp.json()
    if "hourly" not in data:
        raise ValueError(f"Open-Meteo returned no hourly data: {data}")
    return data["hourly"]


async def geocode(city_name: str, client: httpx.AsyncClient) -> dict:
    """Resolve a city name to {name, country, latitude, longitude, timezone}."""
    params = {"name": city_name, "count": 1, "language": "en", "format": "json"}
    resp = await client.get(GEO_URL, params=params)
    resp.raise_for_status()
    data = resp.json()
    results = data.get("results") or []
    if not results:
        raise ValueError(f"Geocoding found no results for '{city_name}'")
    r = results[0]
    return {
        "name": r["name"],
        "country": r.get("country"),
        "latitude": r["latitude"],
        "longitude": r["longitude"],
        "timezone": r.get("timezone"),
    }
