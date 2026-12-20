"""Timely weather input from Open-Meteo's forecast API.

This module deliberately exposes the source data separately from the ERA5
model. The forecast model was trained on ERA5, so live observations must be
validated for bias before they replace the archive features.
"""
import json
import time
from datetime import date, timedelta
from urllib.parse import urlencode
from urllib.request import Request, urlopen


FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
_CACHE = {}
_CACHE_TTL_SECONDS = 600


def fetch_daily_weather(lat, lon, issue_date=None, timeout=10):
    """Return recent and next-day daily precipitation for a district HQ.

    The endpoint requests two past days and one forecast day in UTC. The
    returned cutoff is the day before ``issue_date`` so callers cannot
    accidentally use same-day precipitation as an input feature.
    """
    issue_date = issue_date or date.today()
    if isinstance(issue_date, str):
        issue_date = date.fromisoformat(issue_date)
    params = urlencode({
        "latitude": f"{float(lat):.5f}",
        "longitude": f"{float(lon):.5f}",
        "daily": "precipitation_sum,precipitation_probability_max",
        "past_days": 14,
        "forecast_days": 1,
        "timezone": "UTC",
        "models": "best_match",
    })
    url = f"{FORECAST_URL}?{params}"
    cache_key = (round(float(lat), 5), round(float(lon), 5), issue_date.isoformat())
    cached = _CACHE.get(cache_key)
    if cached and cached[0] > time.time():
        return cached[1]

    request = Request(url, headers={"User-Agent": "AsharWindow/1.0"})
    with urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    daily = payload.get("daily") or {}
    times = daily.get("time") or []
    rain = daily.get("precipitation_sum") or []
    probability = daily.get("precipitation_probability_max") or []
    if len(times) != len(rain) or len(times) != len(probability):
        raise ValueError("Open-Meteo response has incomplete daily precipitation data")

    rows = []
    for stamp, amount, chance in zip(times, rain, probability):
        if amount is None or float(amount) < 0:
            raise ValueError(f"Open-Meteo returned invalid precipitation for {stamp}")
        rows.append({
            "date": stamp,
            "precipitation_mm": round(float(amount), 2),
            "precipitation_probability": None if chance is None else int(chance),
            "is_observed_cutoff": stamp < issue_date.isoformat(),
        })
    observed_through = (issue_date - timedelta(days=1)).isoformat()
    result = {
        "source": "Open-Meteo forecast API (best_match)",
        "model": "best_match",
        "source_url": FORECAST_URL,
        "issue_date": issue_date.isoformat(),
        "observed_through": observed_through,
        "available_live": True,
        "daily": rows,
    }
    _CACHE[cache_key] = (time.time() + _CACHE_TTL_SECONDS, result)
    return result
