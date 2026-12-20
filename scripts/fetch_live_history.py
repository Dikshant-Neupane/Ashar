"""Download Historical Forecast daily precipitation for shipped districts.

This is the historical analogue of the live Forecast API source
(models=best_match, daily precipitation_sum, UTC). Coverage starts around
2022, so this cannot replace the 1991-2025 ERA5 record.
"""
import gzip
import json
import os
import time
from datetime import date, timedelta
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = os.path.join(os.path.dirname(__file__), "..")
URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
START, END = date(2022, 1, 1), date(2025, 12, 31)


def fetch_batch(rows):
    params = urlencode({
        "latitude": ",".join(f"{r['lat']:.5f}" for r in rows),
        "longitude": ",".join(f"{r['lon']:.5f}" for r in rows),
        "daily": "precipitation_sum",
        "start_date": START.isoformat(),
        "end_date": END.isoformat(),
        "timezone": "UTC",
        "models": "best_match",
    })
    req = Request(f"{URL}?{params}", headers={"User-Agent": "AsharWindow/1.0"})
    with urlopen(req, timeout=120) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return payload if isinstance(payload, list) else [payload]


def main():
    districts = json.load(open(os.path.join(ROOT, "data", "districts.json")))
    models = json.load(open(os.path.join(ROOT, "data", "models.json")))
    shipped = [name for name in sorted(districts) if models["districts"][name]["ship"]]
    expected_days = (END - START).days + 1
    series, grid = {}, {}
    for i in range(0, len(shipped), 13):
        names = shipped[i:i + 13]
        rows = [districts[n] for n in names]
        payload = fetch_batch(rows)
        if len(payload) != len(names):
            raise ValueError(f"batch {names}: got {len(payload)} locations")
        for name, item in zip(names, payload):
            daily = item.get("daily") or {}
            times, values = daily.get("time") or [], daily.get("precipitation_sum") or []
            if len(times) != expected_days or len(values) != expected_days:
                raise ValueError(f"{name}: {len(times)} times, {len(values)} values")
            if times[0] != START.isoformat() or times[-1] != END.isoformat():
                raise ValueError(f"{name}: date range {times[0]}..{times[-1]}")
            if any(v is None or float(v) < 0 for v in values):
                raise ValueError(f"{name}: null or negative precipitation")
            series[name] = [round(float(v), 3) for v in values]
            grid[name] = {
                "latitude": item.get("latitude"),
                "longitude": item.get("longitude"),
                "elevation": item.get("elevation"),
                "timezone": item.get("timezone"),
            }
        print("fetched", ", ".join(names), flush=True)
        time.sleep(1)
    out = {
        "source": "Open-Meteo Historical Forecast API",
        "source_url": URL,
        "model": "best_match",
        "variable": "daily precipitation_sum",
        "timezone": "UTC",
        "start": START.isoformat(),
        "end": END.isoformat(),
        "districts": shipped,
        "grid": grid,
        "series": series,
    }
    path = os.path.join(ROOT, "data", "live_history_daily.json.gz")
    with gzip.open(path, "wt") as f:
        json.dump(out, f)
    print("wrote", path, len(shipped), "districts", expected_days, "days")


if __name__ == "__main__":
    main()
