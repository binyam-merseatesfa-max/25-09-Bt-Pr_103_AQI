"""Known cities for the air quality app.

A small registry keeps the frontend city selector simple and lets us pre-resolve
coordinates (and prove geocoding) instead of resolving at request time.
"""

CITIES = {
    "bremen": {
        "name": "Bremen",
        "country": "Germany",
        "latitude": 53.07582,
        "longitude": 8.80717,
        "timezone": "Europe/Berlin",
    },
    "addis-ababa": {
        "name": "Addis Ababa",
        "country": "Ethiopia",
        "latitude": 9.02497,
        "longitude": 38.74689,
        "timezone": "Africa/Addis_Ababa",
    },
}
