"""Walk-forward validation, 77-district expansion.

Eval 2011-2025; thresholds, climatology, model past-years only.
Mountain belt abstains a priori. Gate: belt skill vs evolving
climatology must be > 0 both horizons to ship that belt; districts
with skill <= 0 both horizons get a low-skill flag.
Writes data/validation77.json (VALIDATION77.md is written by hand
from it).

Recalibration (critique fix, 2026-12-19): raw blended probabilities
were miscalibrated (ECE 0.034/0.061). A pooled isotonic map per
horizon, shrunk halfway back to raw, is fit inside the
walk-forward: for eval year Y only on out-of-fold predictions
from years Y-10..Y-1, where each of those years was itself
predicted by a model trained on years before it. That needs OOF
records from 2001, so the record pass runs 2001-2025 and scoring
stays 2011-2025. Pooled across the 56 non-mountain districts
(per-district sets are ~450 correlated instances, too noisy).
Variant choice (Platt rejected: it made Brier worse) was made on
2011-2018 and confirmed on 2019-2025; see
scripts/calibration_variants.py. Served p14 is
max(calibrated p14, calibrated p7), and that is what is scored.
"""
import gzip
import json
import math
import os
import statistics
import sys
from collections import defaultdict
from datetime import date, timedelta

import numpy as np

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
from ashar import (  # noqa: E402
    _skill_ci_by_year,
    calibrate,
    evolving_climatology,
    fit_isotonic,
    features,
    instances,
    onset_day,
    season_index,
    tune_threshold,
)

districts = json.load(open(os.path.join(ROOT, "data", "districts.json")))
raw = json.load(gzip.open(os.path.join(ROOT, "data", "era5_daily.json.gz"), "rt"))
start = date.fromisoformat(raw["start"])
SERIES = {
    n: {start + timedelta(days=i): v for i, v in enumerate(vals)}
    for n, vals in raw["series"].items()
}


def fit_np(X, y, l2=1.0):
    X = np.array(X, float)
    y = np.array(y, float)
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1.0
    Z = np.column_stack([np.ones(len(X)), (X - mu) / sd])
    w = np.zeros(Z.shape[1])
    for _ in range(25):
        p = 1 / (1 + np.exp(-Z @ w))
        g = Z.T @ (p - y)
        g[1:] += l2 * w[1:]
        W = p * (1 - p)
        H = (Z * W[:, None]).T @ Z
        H[1:, 1:] += l2 * np.eye(len(w) - 1)
        step = np.linalg.solve(H, g)
        w -= step
        if np.max(np.abs(step)) < 1e-8:
            break
    return mu, sd, w


def pred_np(model, x):
    mu, sd, w = model
    z = np.concatenate([[1.0], (np.array(x) - mu) / sd])
    return float(1 / (1 + math.exp(-max(-30, min(30, float(z @ w))))))


def brier(pairs):
    return sum((p - y) ** 2 for p, y in pairs) / len(pairs)


def auc(pairs):
    pairs = sorted(pairs)
    ranks, i = {}, 0
    # average ranks for ties, 1-based
    sorted_p = [p for p, _ in pairs]
    rank_of = [0.0] * len(pairs)
    while i < len(pairs):
        j = i
        while j + 1 < len(pairs) and sorted_p[j + 1] == sorted_p[i]:
            j += 1
        for k in range(i, j + 1):
            rank_of[k] = (i + j) / 2 + 1
        i = j + 1
    pos = [(rank_of[k], y) for k, (_, y) in enumerate(pairs) if y == 1]
    npos, nneg = len(pos), len(pairs) - len(pos)
    if not npos or not nneg:
        return None
    return (sum(r for r, _ in pos) - npos * (npos + 1) / 2) / (npos * nneg)


def summarise(pairs_model, pairs_clim):
    return {
        "n": len(pairs_model),
        "model_brier": round(brier(pairs_model), 4),
        "clim_brier": round(brier(pairs_clim), 4),
        "skill": round(1 - brier(pairs_model) / brier(pairs_clim), 3),
        "auc": round(auc(pairs_model), 3) if auc(pairs_model) else None,
    }


def main():
    # records: one per waiting district-day, 2001-2025. 2001-2010
    # exists only as out-of-fold calibration training data.
    records = []
    onset_stats = {}
    for name, meta in sorted(districts.items()):
        series = SERIES[name]
        # full-period threshold/onset sanity (descriptive, not eval)
        th_full = tune_threshold(series, list(range(1991, 2026)), meta["lon"])
        onsets = [onset_day(series, y, th_full) for y in range(1991, 2026)]
        ok = [o for o in onsets if o]
        annual = [sum(v for d, v in series.items() if d.year == y) for y in range(1991, 2026)]
        onset_stats[name] = {
            "threshold_mm": th_full,
            "median_onset_season_index": statistics.median([season_index(o) for o in ok]),
            "onset_iqr_days": (
                statistics.quantiles([season_index(o) for o in ok], n=4)[2]
                - statistics.quantiles([season_index(o) for o in ok], n=4)[0]
            ),
            "undefined_years": len(onsets) - len(ok),
            "median_annual_mm": round(statistics.median(annual)),
            "grid_elevation_m": raw["grid"][name]["elevation"],
        }
        if meta["abstain"]:
            continue
        for year in range(2001, 2026):
            past = list(range(1991, year))
            th = tune_threshold(series, past, meta["lon"])
            # keep None: undefined-onset years belong in climatology
            past_onsets = [onset_day(series, y, th) for y in past]
            models = {}
            for h in (7, 14):
                train = instances(series, past, th, h)
                models[h] = fit_np([r[0] for r in train], [r[1] for r in train])
            onset = onset_day(series, year, th)
            day = date(year, 5, 20)
            end = date(year, 7, 20)
            if onset is not None:
                end = min(end, onset - timedelta(days=1))
            while day <= end:
                feats = features(series, day, th)
                rec = {"district": name, "belt": meta["belt"], "year": year}
                for h in (7, 14):
                    clim = evolving_climatology(past_onsets, day, h)
                    lp = pred_np(models[h], feats)
                    rec[f"blend{h}"] = 0.5 * lp + 0.5 * clim
                    rec[f"clim{h}"] = clim
                    rec[f"logistic{h}"] = lp
                    rec[f"label{h}"] = (
                        1 if onset is not None and day < onset <= day + timedelta(days=h) else 0
                    )
                records.append(rec)
                day += timedelta(days=1)
        print(name, meta["belt"], "records done", flush=True)

    # cache OOF records for calibration-variant analysis
    with gzip.open(os.path.join(ROOT, "data", "oof_records.json.gz"), "wt") as f:
        json.dump(records, f)

    # Isotonic map per horizon per eval year, fit on OOF years
    # Y-10..Y-1 only. 2026 entry (fit on 2016-2025) is the serving
    # map for a future live season.
    calibration_by_year = {}
    for year in range(2011, 2027):
        train = [r for r in records if year - 10 <= r["year"] < year]
        calibration_by_year[str(year)] = {
            str(h): [
                [round(hi, 6), round(v, 6)]
                for hi, v in fit_isotonic(
                    [(r[f"blend{h}"], r[f"label{h}"]) for r in train]
                )
            ]
            for h in (7, 14)
        }
        print("isotonic", year,
              {h: len(calibration_by_year[str(year)][h]) for h in ("7", "14")},
              flush=True)

    pooled = {h: ([], []) for h in (7, 14)}
    pooled_raw = {h: [] for h in (7, 14)}
    raw_pairs = {h: [] for h in (7, 14)}  # (logistic_p, clim_p, label, year)
    per_year = {h: {} for h in (7, 14)}
    by_belt = defaultdict(lambda: {h: ([], []) for h in (7, 14)})
    by_district_pairs = defaultdict(lambda: {h: ([], []) for h in (7, 14)})
    for r in records:
        if r["year"] < 2011:
            continue
        cal = {}
        for h in (7, 14):
            bp = calibration_by_year[str(r["year"])][str(h)]
            cal[h] = calibrate(r[f"blend{h}"], bp)
        cal[14] = max(cal[14], cal[7])  # served monotonicity, scored as served
        raw14 = max(r["blend14"], r["blend7"])
        for h in (7, 14):
            label = r[f"label{h}"]
            mp, cp = (cal[h], label), (r[f"clim{h}"], label)
            pooled[h][0].append(mp)
            pooled[h][1].append(cp)
            pooled_raw[h].append(((r["blend7"] if h == 7 else raw14), label))
            by_belt[r["belt"]][h][0].append(mp)
            by_belt[r["belt"]][h][1].append(cp)
            by_district_pairs[r["district"]][h][0].append(mp)
            by_district_pairs[r["district"]][h][1].append(cp)
            raw_pairs[h].append((r[f"logistic{h}"], r[f"clim{h}"], label, r["year"]))
            bucket = per_year[h].setdefault(r["year"], ([], []))
            bucket[0].append(mp)
            bucket[1].append(cp)
    by_district = {
        name: {str(h): summarise(*pairs[h]) for h in (7, 14)}
        for name, pairs in sorted(by_district_pairs.items())
    }
    result = {
        "pooled": {str(h): summarise(*pooled[h]) for h in (7, 14)},
        "by_belt": {
            belt: {str(h): summarise(*v[h]) for h in (7, 14)}
            for belt, v in sorted(by_belt.items())
        },
        "by_district": by_district,
        "onset_stats": onset_stats,
        "low_skill_districts": [
            n for n, v in by_district.items() if v["7"]["skill"] <= 0 and v["14"]["skill"] <= 0
        ],
        "calibration": {},
        "calibration_by_year": calibration_by_year,
        "pooled_uncalibrated": {
            str(h): {
                "model_brier": round(brier(pooled_raw[h]), 4),
                "skill": round(1 - brier(pooled_raw[h]) / brier(pooled[h][1]), 3),
            }
            for h in (7, 14)
        },
        "ece_uncalibrated": {},
        "ece": {},
        "skill_ci95_year_cluster": {
            str(h): [round(x, 3) for x in _skill_ci_by_year(per_year[h])]
            for h in (7, 14)
        },
        # verify the 0.5 blend weight: skill by weight on the
        # selection period vs the confirmation period (raw logistic
        # p14 here, before the served max() fix)
        "blend_weight_check": {
            str(h): {
                period: {
                    str(w): round(
                        1
                        - brier([(w * lp + (1 - w) * cp, y) for lp, cp, y, yr in raw_pairs[h] if lo <= yr <= hi])
                        / brier([(cp, y) for lp, cp, y, yr in raw_pairs[h] if lo <= yr <= hi]),
                        3,
                    )
                    for w in (0.0, 0.25, 0.5, 0.75, 1.0)
                }
                for period, (lo, hi) in {
                    "2011-2018": (2011, 2018),
                    "2019-2025": (2019, 2025),
                }.items()
            }
            for h in (7, 14)
        },
    }
    for h in (7, 14):
        bins = []
        for lo in [i / 10 for i in range(10)]:
            sel = [(p, y) for p, y in pooled[h][0] if lo <= p < lo + 0.1]
            if sel:
                bins.append({
                    "bin": f"{lo:.1f}-{lo + 0.1:.1f}", "n": len(sel),
                    "mean_pred": round(sum(p for p, _ in sel) / len(sel), 3),
                    "observed": round(sum(y for _, y in sel) / len(sel), 3),
                })
        result["calibration"][str(h)] = bins
        result["ece"][str(h)] = round(
            sum(b["n"] * abs(b["mean_pred"] - b["observed"]) for b in bins)
            / len(pooled[h][0]),
            3,
        )
    for h in (7, 14):
        bins = []
        for lo in [i / 10 for i in range(10)]:
            sel = [(p, y) for p, y in pooled_raw[h] if lo <= p < lo + 0.1]
            if sel:
                bins.append((len(sel), sum(p for p, _ in sel) / len(sel),
                             sum(y for _, y in sel) / len(sel)))
        result["ece_uncalibrated"][str(h)] = round(
            sum(n * abs(mp - ob) for n, mp, ob in bins) / len(pooled_raw[h]), 3
        )
    json.dump(result, open(os.path.join(ROOT, "data", "validation77.json"), "w"), indent=1)
    print(json.dumps(result["pooled"], indent=1))
    print(json.dumps(result["by_belt"], indent=1))
    print("low skill both:", result["low_skill_districts"])


if __name__ == "__main__":
    main()
