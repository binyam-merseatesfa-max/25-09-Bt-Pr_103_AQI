"""API-level tests against the FastAPI app.

These hit the live Open-Meteo API (no mocking) to verify the full path:
endpoint -> client -> aggregation -> response shape. They are marked 'api' so
they can be deselected in offline/CI-limited runs: pytest -m 'not api'.
"""

import pytest
from fastapi.testclient import TestClient

from backend.app import _get_storage, _get_wishlist, app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _clear_storage():
    """Reset the in-memory cache and wishlist before each test for isolation."""
    storage = _get_storage()
    storage._data.clear()
    storage._hits.clear()
    wl = _get_wishlist()
    wl._counts.clear()
    wl._first.clear()
    wl._last.clear()
    yield


@pytest.mark.api
def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


@pytest.mark.api
def test_list_cities():
    r = client.get("/api/cities")
    assert r.status_code == 200
    cities = r.json()
    assert "bremen" in cities
    assert "addis-ababa" in cities
    assert cities["bremen"]["name"] == "Bremen"


@pytest.mark.api
def test_unknown_city_returns_404():
    r = client.get("/api/aqi", params={"city": "atlantis"})
    assert r.status_code == 404


@pytest.mark.api
def test_aqi_bremen_full_shape():
    r = client.get("/api/aqi", params={"city": "bremen"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["city_id"] == "bremen"
    assert body["geo"]["name"] == "Bremen"
    assert isinstance(body["aqi_daily"], list)
    assert 3 <= len(body["aqi_daily"]) <= 5  # 5-day window, some days may drop
    d = body["aqi_daily"][0]
    for key in (
        "date", "aqi_max", "aqi_avg", "dominant_pollen",
        "dominant_pollen_value", "has_pollen", "allergy_index",
        "aqi_label", "aqi_color",
    ):
        assert key in d, f"missing {key}"
    assert d["has_pollen"] is True  # Bremen has pollen
    assert 0 <= d["allergy_index"] <= 100


@pytest.mark.api
def test_aqi_addis_ababa_degrades_to_aqi_only():
    r = client.get("/api/aqi", params={"city": "addis-ababa"})
    assert r.status_code == 200, r.text
    body = r.json()
    d = body["aqi_daily"][0]
    assert d["has_pollen"] is False  # Addis Ababa has no pollen data
    assert d["dominant_pollen"] is None
    # degrade-aware: index == aqi_max
    assert d["allergy_index"] == d["aqi_max"]


@pytest.mark.api
def test_cache_serves_second_request_from_cache():
    r1 = client.get("/api/aqi", params={"city": "bremen"})
    assert r1.status_code == 200
    assert r1.json()["served_from_cache"] is False
    r2 = client.get("/api/aqi", params={"city": "bremen"})
    assert r2.status_code == 200
    assert r2.json()["served_from_cache"] is True
    assert r2.json()["hit_count"] == 2


# ---- Wishlist endpoints (no external API, but kept with api mark for simplicity) ----

@pytest.mark.api
def test_wishlist_add_and_get():
    r = client.post("/api/wishlist", json={"city": "Paris, France"})
    assert r.status_code == 200
    assert r.json()["city"] == "Paris, France"
    assert r.json()["request_count"] == 1

    r = client.post("/api/wishlist", json={"city": "Paris, France"})
    assert r.json()["request_count"] == 2

    r = client.post("/api/wishlist", json={"city": "Tokyo, Japan"})
    assert r.json()["request_count"] == 1

    r = client.get("/api/wishlist")
    assert r.status_code == 200
    top = r.json()
    assert len(top) == 2
    assert top[0]["city_name"] == "Paris, France"
    assert top[0]["request_count"] == 2
    assert top[1]["city_name"] == "Tokyo, Japan"
    assert top[1]["request_count"] == 1


@pytest.mark.api
def test_wishlist_rejects_empty():
    r = client.post("/api/wishlist", json={"city": "   "})
    assert r.status_code == 422


@pytest.mark.api
def test_wishlist_normalizes_whitespace():
    r = client.post("/api/wishlist", json={"city": "  Berlin   Germany  "})
    assert r.status_code == 200
    assert r.json()["city"] == "Berlin Germany"


@pytest.mark.api
def test_wishlist_get_empty():
    r = client.get("/api/wishlist")
    assert r.status_code == 200
    assert r.json() == []
