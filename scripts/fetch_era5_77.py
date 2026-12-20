"""Fetch ERA5 daily precipitation 1991-2025 for 77 district HQs.

Open-Meteo archive API, models=era5 pinned, CC BY 4.0 data,
free tier non-commercial. Stores compact gzip: values only,
start 1991-01-01, plus grid elevation per district.
"""
import gzip
import json
import os
import urllib.parse
import urllib.request

ROOT = os.path.join(os.path.dirname(__file__), "..")
districts = json.load(open(os.path.join(ROOT, "data", "districts.json")))
names = sorted(districts)
out = {"start": "1991-01-01", "end": "2025-12-31", "model": "era5", "series": {}, "grid": {}}
BATCH = 11
for i in range(0, len(names), BATCH):
    batch = names[i : i + BATCH]
    params = {
        "latitude": ",".join(str(districts[n]["lat"]) for n in batch),
        "longitude": ",".join(str(districts[n]["lon"]) for n in batch),
        "start_date": "1991-01-01",
        "end_date": "2025-12-31",
        "daily": "precipitation_sum",
        "models": "era5",
        "timezone": "Asia/Kathmandu",
    }
    url = "https://archive-api.open-meteo.com/v1/archive?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=180) as r:
        data = json.load(r)
    if isinstance(data, dict):
        data = [data]
    assert len(data) == len(batch), (len(data), batch)
    for name, d in zip(batch, data):
        vals = d["daily"]["precipitation_sum"]
        times = d["daily"]["time"]
        assert len(vals) == 12784 and times[0] == "1991-01-01" and times[-1] == "2025-12-31", name
        assert all(v is not None and v >= 0 for v in vals), name
        out["series"][name] = [round(v, 2) for v in vals]
        out["grid"][name] = {
            "lat": d["latitude"],
            "lon": d["longitude"],
            "elevation": d.get("elevation"),
        }
        print(name, d["latitude"], d["longitude"], d.get("elevation"), len(vals))
path = os.path.join(ROOT, "data", "era5_daily.json.gz")
with gzip.open(path, "wt") as f:
    json.dump(out, f)
print("wrote", path, os.path.getsize(path))
