"""Precompute per-district, per-prediction-year models for serving.

Critique fix 2026-12-19: previously one model trained on 1991-2025
served every backtest date, so a 2015 prediction used 2016-2025
data (leakage; climatology was identical for 2015 and 2025). Now
the model for prediction year Y is fitted on years < Y only
(threshold, logistic, climatology). Year 2026 is the final model
trained on 1991-2025, for a future live season.

Final probability = 0.5*isotonic + 0.5*raw where raw =
0.5 * logistic + 0.5 * evolving climatology and the pooled
isotonic map for prediction year Y comes from validation77.json
calibration_by_year (fit on out-of-fold predictions from years
Y-10..Y-1 only).
Abstain: mountain belt (ERA5 not credible) + districts with
walk-forward skill <= 0 at both horizons (validation77.json).
Note: the ship/abstain selection itself uses full-period
validation skill, so it is post-hoc for early prediction years.
"""
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from validate77 import SERIES, districts, fit_np  # noqa: E402
from ashar import instances, onset_day, season_index, tune_threshold  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
validation = json.load(open(os.path.join(ROOT, "data", "validation77.json")))
low_skill = set(validation["low_skill_districts"])
PREDICTION_YEARS = range(2011, 2027)
models = {}
for name, meta in sorted(districts.items()):
    if meta["abstain"]:
        models[name] = {"ship": False, "reason": "Mountain belt: ERA5 rainfall amounts are not credible here."}
        continue
    if name in low_skill:
        sk = validation["by_district"][name]
        models[name] = {
            "ship": False,
            "reason": (
                "No demonstrated skill over climatology in walk-forward "
                f"validation (7d {sk['7']['skill']:+.3f}, 14d {sk['14']['skill']:+.3f})."
            ),
        }
        continue
    series = SERIES[name]
    by_year = {}
    for year in PREDICTION_YEARS:
        past = list(range(1991, year))
        th = tune_threshold(series, past, meta["lon"])
        entry = {
            "threshold_mm": th,
            "trained_years": f"1991-{year - 1}",
            "horizons": {},
        }
        for h in (7, 14):
            rows = instances(series, past, th, h)
            mu, sd, w = fit_np([r[0] for r in rows], [r[1] for r in rows])
            entry["horizons"][str(h)] = {
                "mu": [round(float(x), 6) for x in mu],
                "sd": [round(float(x), 6) for x in sd],
                "w": [round(float(x), 6) for x in w],
            }
        onsets = [onset_day(series, y, th) for y in past]  # keep None
        entry["past_onset_season_index"] = [
            season_index(o) if o else None for o in onsets
        ]
        ok = [i for i in entry["past_onset_season_index"] if i is not None]
        entry["median_onset_season_index"] = statistics.median(ok)
        by_year[str(year)] = entry
    models[name] = {
        "ship": True,
        "by_year": by_year,
        "skill": {h: validation["by_district"][name][h]["skill"] for h in ("7", "14")},
    }
    print(name, "ship", by_year["2026"]["threshold_mm"], models[name]["skill"])
# pooled calibration stored once, not duplicated per district
out = {
    "blend_model_weight": 0.5,
    "prediction_years": [2011, 2026],
    "calibration_by_year": validation["calibration_by_year"],
    "districts": models,
}
path = os.path.join(ROOT, "data", "models.json")
json.dump(out, open(path, "w"), indent=1)
shipped = sum(1 for m in models.values() if m["ship"])
print("wrote", path, "shipped", shipped, "abstain", len(models) - shipped)
