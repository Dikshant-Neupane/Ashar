"""Geocode district HQs via Open-Meteo (GeoNames), verify admin2.

Writes data/districts.json. A result is accepted only when its
admin2 (district) fuzzy-matches the district name, or the HQ name
equals the district name and province matches. Everything else is
printed for manual review and the script exits nonzero.
"""
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))
from districts_meta import DISTRICT_META  # noqa: E402

ALIASES = {  # geocoder admin2 spellings -> district
    "terathum": "Terhathum",
    "kapilbastu": "Kapilvastu",
    "nawalparasi": None,  # split district, province decides
    "rukum": None,
    "kavrepalanchowk": "Kavrepalanchok",
    "sindhupalchowk": "Sindhupalchok",
    "tanahu": "Tanahun",
    "syanja": "Syangja",
    "achhaam": "Achham",
    "bhaktpur": "Bhaktapur",
    "dhanusa": "Dhanusha",
    "manag": "Manang",
}


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z]", "", s.lower())


def geocode(name):
    url = "https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
        {"name": name, "count": 10, "language": "en", "format": "json", "countryCode": "NP"}
    )
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r).get("results", [])


VARIANTS = {"Okhaldhunga": "Okhaldhunga", "Sarlahi": "Malangawa",
            "Dhading": "Dhading", "Jajarkot": "Jajarkot", "Dadeldhura": "Amargadhi"}
# Geocoder lacks/wrong-admin for these; coords verified 2026-12-19
# (Besisahar geocoder point, admin2 wrong; Sandhikharka Wikipedia/Mapcarta).
OVERRIDES = {"Lamjung": (28.231, 84.377), "Arghakhanchi": (27.974, 83.133)}


def main():
    out, problems = {}, []
    if os.path.exists("/tmp/districts_partial.json"):
        out = json.load(open("/tmp/districts_partial.json"))
    for district, (province, belt, hq) in DISTRICT_META.items():
        if district in out:
            continue
        if district in OVERRIDES:
            lat, lon = OVERRIDES[district]
            out[district] = {"province": province, "belt": belt, "hq": hq,
                             "lat": lat, "lon": lon, "geocode_name": hq,
                             "geocode_admin2": "manual-override",
                             "abstain": belt == "mountain",
                             "bias_flag": belt in ("hill", "valley", "inner-terai")}
            print(district, hq, lat, lon, "override")
            continue
        results = geocode(VARIANTS.get(district, hq))
        chosen = None
        for r in results:
            admin2 = norm(r.get("admin2"))
            match = norm(ALIASES.get(admin2, admin2) or "") == norm(district) or admin2 == norm(district)
            split_ok = admin2 in ("nawalparasi", "rukum") and province in (
                r.get("admin1") or ""
            )
            if match or split_ok:
                if chosen is None or (r.get("population") or 0) > (
                    chosen.get("population") or 0
                ):
                    chosen = r
        if chosen is None:
            problems.append((district, hq, [(r.get("name"), r.get("admin1"), r.get("admin2")) for r in results[:4]]))
            continue
        out[district] = {
            "province": province,
            "belt": belt,
            "hq": hq,
            "lat": chosen["latitude"],
            "lon": chosen["longitude"],
            "geocode_name": chosen.get("name"),
            "geocode_admin2": chosen.get("admin2"),
            "abstain": belt == "mountain",
            "bias_flag": belt in ("hill", "valley", "inner-terai"),
        }
        print(district, hq, chosen["latitude"], chosen["longitude"], chosen.get("admin2"))
    if problems:
        print("\nUNRESOLVED:")
        for p in problems:
            print(p)
        json.dump(out, open("/tmp/districts_partial.json", "w"), indent=1)
        sys.exit(1)
    path = os.path.join(os.path.dirname(__file__), "..", "data", "districts.json")
    json.dump(out, open(path, "w"), indent=1)
    print("wrote", path, len(out))


if __name__ == "__main__":
    main()
