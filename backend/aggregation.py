"""Hourly -> daily aggregation, AQI bands, and degrade-aware allergy index.

Pure functions, no I/O. The main unit under test.
"""

from __future__ import annotations

from collections import defaultdict

POLLEN_TYPES = (
    "alder_pollen",
    "birch_pollen",
    "grass_pollen",
    "mugwort_pollen",
    "olive_pollen",
    "ragweed_pollen",
)

# European AQI bands: (upper_bound, label, color)
_AQI_BANDS = (
    (20, "Good", "#22c55e"),
    (40, "Fair", "#eab308"),
    (60, "Moderate", "#f97316"),
    (80, "Poor", "#ef4444"),
    (100, "Very Poor", "#991b1b"),
)

# Pollen concentration (grains/m^3) considered "max" for the 0-100 score.
_POLLEN_MAX = 50.0


def aqi_band(aqi: int) -> dict:
    """Return {label, color} for a European AQI value (0-100)."""
    for upper, label, color in _AQI_BANDS:
        if aqi <= upper:
            return {"label": label, "color": color}
    # Values above 100 (shouldn't happen) -> Very Poor
    return {"label": "Very Poor", "color": "#991b1b"}


def compute_allergy_index(
    aqi: int,
    pollen_value: float | None,
    has_pollen: bool,
) -> int:
    """Compute a 0-100 allergy index, degrading to AQI when pollen unavailable.

    - With pollen: 0.6*aqi + 0.4*pollen_score, pollen_score = min(100, val/50*100)
    - Without pollen: aqi
    """
    if not has_pollen or pollen_value is None:
        return int(round(aqi))
    pollen_score = min(100.0, (pollen_value / _POLLEN_MAX) * 100.0)
    return int(round(0.6 * aqi + 0.4 * pollen_score))


def aggregate_hourly_to_daily(hourly: dict) -> list[dict]:
    """Aggregate Open-Meteo hourly data into per-day summaries.

    Input: dict with parallel lists under keys 'time', 'european_aqi', and the
    six POLLEN_TYPES.

    Output: list of daily dicts (chronological), each:
        {
          date, aqi_max, aqi_avg,
          dominant_pollen, dominant_pollen_value, has_pollen,
          allergy_index,
          aqi_label, aqi_color,
        }
    Days with no non-null AQI are dropped.
    """
    times = hourly["time"]
    aqis = hourly["european_aqi"]

    # Group hour indices by date string (YYYY-MM-DD)
    by_day: dict[str, list[int]] = defaultdict(list)
    for i, ts in enumerate(times):
        day = ts[:10]  # 'YYYY-MM-DD'
        by_day[day].append(i)

    days: list[dict] = []
    for day in sorted(by_day):
        idxs = by_day[day]

        # AQI: collect non-null values for this day
        aqi_vals = [aqis[i] for i in idxs if aqis[i] is not None]
        if not aqi_vals:
            continue  # drop day with no AQI data
        aqi_max = max(aqi_vals)
        aqi_avg = round(sum(aqi_vals) / len(aqi_vals))

        # Pollen: per-type daily max, then dominant = highest max
        pollen_max: dict[str, float] = {}
        for ptype in POLLEN_TYPES:
            vals = [hourly[ptype][i] for i in idxs if hourly[ptype][i] is not None]
            pollen_max[ptype] = max(vals) if vals else None

        # has_pollen = any pollen type has non-null data this day
        has_pollen = any(v is not None for v in pollen_max.values())

        if has_pollen:
            # dominant = type with the highest non-null max
            dominant_pollen, dominant_pollen_value = max(
                ((p, v) for p, v in pollen_max.items() if v is not None),
                key=lambda kv: kv[1],
            )
        else:
            dominant_pollen = None
            dominant_pollen_value = None

        index = compute_allergy_index(
            aqi=aqi_max,
            pollen_value=dominant_pollen_value,
            has_pollen=has_pollen,
        )

        band = aqi_band(aqi_max)
        days.append({
            "date": day,
            "aqi_max": aqi_max,
            "aqi_avg": aqi_avg,
            "dominant_pollen": dominant_pollen,
            "dominant_pollen_value": dominant_pollen_value,
            "has_pollen": has_pollen,
            "allergy_index": index,
            "aqi_label": band["label"],
            "aqi_color": band["color"],
        })

    return days
