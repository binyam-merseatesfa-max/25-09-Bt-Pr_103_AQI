"""Tests for hourly -> daily aggregation, AQI bands, and degrade-aware index."""


from backend.aggregation import (
    aggregate_hourly_to_daily,
    aqi_band,
    compute_allergy_index,
)


def _ts(day: str, hour: int) -> str:
    return f"{day}T{hour:02d}:00"


# ---- AQI bands --------------------------------------------------------------


def test_aqi_band_boundaries():
    assert aqi_band(0)["label"] == "Good"
    assert aqi_band(20)["label"] == "Good"         # 20 inclusive -> Good (EU AQI spec)
    assert aqi_band(21)["label"] == "Fair"
    assert aqi_band(40)["label"] == "Fair"         # 40 inclusive -> Fair
    assert aqi_band(41)["label"] == "Moderate"
    assert aqi_band(60)["label"] == "Moderate"     # 60 inclusive -> Moderate
    assert aqi_band(61)["label"] == "Poor"
    assert aqi_band(80)["label"] == "Poor"         # 80 inclusive -> Poor
    assert aqi_band(81)["label"] == "Very Poor"
    assert aqi_band(100)["label"] == "Very Poor"


def test_aqi_band_color_present():
    for v in [0, 20, 40, 60, 80, 100]:
        assert aqi_band(v)["color"].startswith("#")


# ---- Allergy index ----------------------------------------------------------


def test_allergy_index_with_pollen():
    # aqi=40, dominant pollen=50 -> pollen_score=100
    # index = 0.6*40 + 0.4*100 = 24 + 40 = 64
    assert compute_allergy_index(aqi=40, pollen_value=50, has_pollen=True) == 64


def test_allergy_index_pollen_capped():
    # pollen way above 50 -> pollen_score capped at 100
    # index = 0.6*40 + 0.4*100 = 64
    assert compute_allergy_index(aqi=40, pollen_value=500, has_pollen=True) == 64


def test_allergy_index_degrades_to_aqi_when_no_pollen():
    assert compute_allergy_index(aqi=33, pollen_value=None, has_pollen=False) == 33
    assert compute_allergy_index(aqi=55, pollen_value=0, has_pollen=False) == 55


# ---- Aggregation ------------------------------------------------------------


def test_aggregate_basic_two_days():
    """Two days of hourly data -> two daily summaries."""
    hourly = {
        "time": [_ts("2025-01-01", h) for h in range(24)]
        + [_ts("2025-01-02", h) for h in range(24)],
        "european_aqi": [10] * 24 + [30] * 24,
        "alder_pollen": [5] * 24 + [0] * 24,
        "birch_pollen": [20] * 24 + [10] * 24,
        "grass_pollen": [0] * 24 + [40] * 24,
        "mugwort_pollen": [0] * 24 + [0] * 24,
        "olive_pollen": [0] * 24 + [0] * 24,
        "ragweed_pollen": [0] * 24 + [0] * 24,
    }
    days = aggregate_hourly_to_daily(hourly)
    assert len(days) == 2

    d1, d2 = days
    assert d1["date"] == "2025-01-01"
    assert d1["aqi_max"] == 10
    assert d1["aqi_avg"] == 10
    assert d1["dominant_pollen"] == "birch_pollen"   # max=20
    assert d1["dominant_pollen_value"] == 20
    assert d1["has_pollen"] is True
    # index = 0.6*10 + 0.4*(20/50*100) = 6 + 16 = 22
    assert d1["allergy_index"] == 22

    assert d2["date"] == "2025-01-02"
    assert d2["aqi_max"] == 30
    assert d2["dominant_pollen"] == "grass_pollen"   # max=40
    assert d2["dominant_pollen_value"] == 40
    assert d2["has_pollen"] is True
    # index = 0.6*30 + 0.4*(40/50*100) = 18 + 32 = 50
    assert d2["allergy_index"] == 50


def test_aggregate_skips_missing_aqi_hours():
    """Hours with None AQI are ignored in aggregation."""
    hourly = {
        "time": [_ts("2025-01-01", h) for h in range(24)],
        "european_aqi": [None] * 12 + [20, 40, 60, 80, 100, 20, 40, 60, 80, 100, 20, 40],
        "alder_pollen": [0] * 24,
        "birch_pollen": [0] * 24,
        "grass_pollen": [0] * 24,
        "mugwort_pollen": [0] * 24,
        "olive_pollen": [0] * 24,
        "ragweed_pollen": [0] * 24,
    }
    days = aggregate_hourly_to_daily(hourly)
    assert len(days) == 1
    d = days[0]
    assert d["aqi_max"] == 100
    # avg of non-null: [20,40,60,80,100,20,40,60,80,100,20,40] sum=660/12=55
    assert d["aqi_avg"] == 55
    # pollen values are 0 (not None) -> data IS available, has_pollen True
    assert d["has_pollen"] is True
    assert d["dominant_pollen_value"] == 0
    # index = 0.6*100 + 0.4*0 = 60 (low pollen contribution)
    assert d["allergy_index"] == 60


def test_aggregate_all_pollen_none_degrades_to_aqi():
    """Addis Ababa case: all pollen None -> has_pollen False, index == aqi_max."""
    hourly = {
        "time": [_ts("2025-01-01", h) for h in range(24)],
        "european_aqi": [33] * 24,
        "alder_pollen": [None] * 24,
        "birch_pollen": [None] * 24,
        "grass_pollen": [None] * 24,
        "mugwort_pollen": [None] * 24,
        "olive_pollen": [None] * 24,
        "ragweed_pollen": [None] * 24,
    }
    days = aggregate_hourly_to_daily(hourly)
    assert len(days) == 1
    d = days[0]
    assert d["has_pollen"] is False
    assert d["dominant_pollen"] is None
    assert d["dominant_pollen_value"] is None
    assert d["allergy_index"] == 33


def test_aggregate_preserves_day_order():
    """Days come out sorted chronologically."""
    hourly = {
        "time": [_ts("2025-01-03", h) for h in range(24)]
        + [_ts("2025-01-01", h) for h in range(24)]
        + [_ts("2025-01-02", h) for h in range(24)],
        "european_aqi": [10] * 72,
        "alder_pollen": [0] * 72,
        "birch_pollen": [0] * 72,
        "grass_pollen": [0] * 72,
        "mugwort_pollen": [0] * 72,
        "olive_pollen": [0] * 72,
        "ragweed_pollen": [0] * 72,
    }
    days = aggregate_hourly_to_daily(hourly)
    assert [d["date"] for d in days] == ["2025-01-01", "2025-01-02", "2025-01-03"]


def test_aggregate_handles_all_none_aqi_day():
    """A day where every AQI hour is None is dropped (no data)."""
    hourly = {
        "time": [_ts("2025-01-01", h) for h in range(24)]
        + [_ts("2025-01-02", h) for h in range(24)],
        "european_aqi": [None] * 24 + [20] * 24,
        "alder_pollen": [0] * 48,
        "birch_pollen": [0] * 48,
        "grass_pollen": [0] * 48,
        "mugwort_pollen": [0] * 48,
        "olive_pollen": [0] * 48,
        "ragweed_pollen": [0] * 48,
    }
    days = aggregate_hourly_to_daily(hourly)
    assert len(days) == 1
    assert days[0]["date"] == "2025-01-02"
