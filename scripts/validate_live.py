"""Bias comparison and issuance-time backtest for the live source.

Gate and design: LIVE_VALIDATION_PLAN.md (written before results).
Eval years 2023-2025; correction factors for year Y use only live-source
years before Y. Labels remain ERA5-defined onset.
"""
import gzip
import json
import math
import os
import statistics
import sys
from collections import defaultdict
from datetime import date, timedelta

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
from ashar import (  # noqa: E402
    auc,
    brier,
    calibrate,
    evolving_climatology,
    features,
    load_series,
    onset_day,
)

DISTRICTS = json.load(open(os.path.join(ROOT, "data", "districts.json")))
MODELS = json.load(open(os.path.join(ROOT, "data", "models.json")))
ERA = load_series(os.path.join(ROOT, "data", "era5_daily.json.gz"))
LIVE = load_series(os.path.join(ROOT, "data", "live_history_daily.json.gz"))
SHIPPED = [n for n in sorted(DISTRICTS) if MODELS["districts"][n]["ship"]]
EVAL_YEARS = [2023, 2024, 2025]


def season_days(year):
    day = date(year, 5, 1)
    while day <= date(year, 8, 31):
        yield day
        day += timedelta(days=1)


def correction_factors(before_year):
    """District ERA/live ratio shrunk halfway to belt ratio, clipped."""
    years = [y for y in range(2022, before_year)]
    if not years:
        raise ValueError("no prior live-source years")
    district_ratio, belt_totals = {}, defaultdict(lambda: [0.0, 0.0])
    for name in SHIPPED:
        era_total = live_total = 0.0
        for year in years:
            for day in season_days(year):
                era_total += ERA[name][day]
                live_total += LIVE[name][day]
        district_ratio[name] = era_total / live_total if live_total else 1.0
        belt = DISTRICTS[name]["belt"]
        belt_totals[belt][0] += era_total
        belt_totals[belt][1] += live_total
    belt_ratio = {b: e / l if l else 1.0 for b, (e, l) in belt_totals.items()}
    factors = {}
    for name in SHIPPED:
        raw = 0.5 * district_ratio[name] + 0.5 * belt_ratio[DISTRICTS[name]["belt"]]
        factors[name] = {
            "factor": round(min(4.0, max(0.25, raw)), 6),
            "district_ratio": round(district_ratio[name], 6),
            "belt_ratio": round(belt_ratio[DISTRICTS[name]["belt"]], 6),
            "fit_years": years,
        }
    return factors


def scaled(series, factor):
    return {day: value * factor for day, value in series.items()}


def logistic_p(entry, horizon, feats):
    m = entry["horizons"][str(horizon)]
    s = m["w"][0] + sum(
        m["w"][j + 1] * (feats[j] - m["mu"][j]) / m["sd"][j]
        for j in range(len(feats))
    )
    return 1 / (1 + math.exp(-max(-30, min(30, s))))


def served_probs(name, year, day, series, threshold, past_onsets):
    feats = features(series, day, threshold, available_through=day - timedelta(days=1))
    entry = MODELS["districts"][name]["by_year"][str(year)]
    probs = {}
    for horizon in (7, 14):
        clim = evolving_climatology(past_onsets, day, horizon)
        raw = 0.5 * logistic_p(entry, horizon, feats) + 0.5 * clim
        probs[horizon] = calibrate(
            raw, MODELS["calibration_by_year"][str(year)][str(horizon)]
        )
    probs[14] = max(probs[14], probs[7])
    return probs


def ece(pairs):
    total = 0.0
    for i in range(10):
        lo, hi = i / 10, (i + 1) / 10
        sel = [(p, y) for p, y in pairs if lo <= p < hi or (i == 9 and p == 1)]
        if sel:
            total += len(sel) * abs(
                sum(p for p, _ in sel) / len(sel) - sum(y for _, y in sel) / len(sel)
            )
    return total / len(pairs)


def summarise(pairs_by_variant, clim_pairs):
    out = {}
    clim_brier = brier(clim_pairs)
    for variant, pairs in pairs_by_variant.items():
        out[variant] = {
            "n": len(pairs),
            "brier": round(brier(pairs), 6),
            "skill_vs_climatology": round(1 - brier(pairs) / clim_brier, 6),
            "auc": round(auc(pairs), 6) if auc(pairs) is not None else None,
            "ece": round(ece(pairs), 6),
        }
    out["climatology"] = {
        "n": len(clim_pairs),
        "brier": round(clim_brier, 6),
        "skill_vs_climatology": 0.0,
        "auc": round(auc(clim_pairs), 6),
        "ece": round(ece(clim_pairs), 6),
    }
    return out


def bias_rows():
    rows = {}
    for name in SHIPPED:
        days = [d for y in range(2022, 2026) for d in season_days(y)]
        era = [ERA[name][d] for d in days]
        live = [LIVE[name][d] for d in days]
        mean_era, mean_live = statistics.mean(era), statistics.mean(live)
        cov = sum((a - mean_era) * (b - mean_live) for a, b in zip(era, live))
        denom = math.sqrt(
            sum((a - mean_era) ** 2 for a in era)
            * sum((b - mean_live) ** 2 for b in live)
        )
        onset_diffs, missed = [], 0
        for year in range(2022, 2026):
            threshold = MODELS["districts"][name]["by_year"][str(year)]["threshold_mm"]
            era_onset = onset_day(ERA[name], year, threshold)
            live_onset = onset_day(LIVE[name], year, threshold)
            if era_onset and live_onset:
                onset_diffs.append((live_onset - era_onset).days)
            elif era_onset or live_onset:
                missed += 1
        rows[name] = {
            "belt": DISTRICTS[name]["belt"],
            "season_era_total_mm": round(sum(era), 1),
            "season_live_total_mm": round(sum(live), 1),
            "live_to_era_ratio": round(sum(live) / sum(era), 4),
            "mean_bias_live_minus_era_mm_day": round(mean_live - mean_era, 4),
            "mae_mm_day": round(statistics.mean(abs(b - a) for a, b in zip(era, live)), 4),
            "correlation": round(cov / denom, 4) if denom else None,
            "era_wet_day_rate": round(sum(v >= 1 for v in era) / len(era), 4),
            "live_wet_day_rate": round(sum(v >= 1 for v in live) / len(live), 4),
            "onset_diff_days_live_minus_era": onset_diffs,
            "onset_median_diff_days": statistics.median(onset_diffs) if onset_diffs else None,
            "onset_missed_or_extra_years": missed,
        }
    return rows


def belt_bias(rows):
    out = {}
    for belt in sorted({r["belt"] for r in rows.values()}):
        sel = [r for r in rows.values() if r["belt"] == belt]
        diffs = [d for r in sel for d in r["onset_diff_days_live_minus_era"]]
        out[belt] = {
            "districts": len(sel),
            "live_to_era_ratio": round(
                sum(r["season_live_total_mm"] for r in sel)
                / sum(r["season_era_total_mm"] for r in sel), 4),
            "median_district_ratio": round(
                statistics.median(r["live_to_era_ratio"] for r in sel), 4),
            "mean_mae_mm_day": round(statistics.mean(r["mae_mm_day"] for r in sel), 4),
            "median_correlation": round(
                statistics.median(r["correlation"] for r in sel), 4),
            "onset_median_diff_days": statistics.median(diffs) if diffs else None,
            "onset_missed_or_extra_years": sum(
                r["onset_missed_or_extra_years"] for r in sel),
        }
    return out


def backtest():
    variants = ("uncorrected", "corrected", "era5_reference")
    pooled = {h: {v: [] for v in variants} for h in (7, 14)}
    clim = {h: [] for h in (7, 14)}
    by_belt = defaultdict(lambda: {h: {v: [] for v in variants} for h in (7, 14)})
    belt_clim = defaultdict(lambda: {h: [] for h in (7, 14)})
    by_year = defaultdict(lambda: {h: {v: [] for v in variants} for h in (7, 14)})
    year_clim = defaultdict(lambda: {h: [] for h in (7, 14)})
    crossed_early = {"uncorrected": 0, "corrected": 0, "instances": 0}
    factors_by_year = {}
    for year in EVAL_YEARS:
        factors = correction_factors(year)
        factors_by_year[str(year)] = factors
        for name in SHIPPED:
            entry = MODELS["districts"][name]["by_year"][str(year)]
            threshold = entry["threshold_mm"]
            past_onsets = [
                date(2001, 5, 20) + timedelta(days=idx) if idx is not None else None
                for idx in entry["past_onset_season_index"]
            ]
            onset = onset_day(ERA[name], year, threshold)
            corrected = scaled(LIVE[name], factors[name]["factor"])
            day, end = date(year, 5, 20), date(year, 7, 20)
            if onset is not None:
                end = min(end, onset - timedelta(days=1))
            while day <= end:
                crossed_early["instances"] += 1
                for variant, series in (
                    ("uncorrected", LIVE[name]),
                    ("corrected", corrected),
                ):
                    trailing5 = sum(
                        series[day - timedelta(days=i)] for i in range(1, 6)
                    )
                    if trailing5 >= threshold:
                        crossed_early[variant] += 1
                probs = {
                    "uncorrected": served_probs(
                        name, year, day, LIVE[name], threshold, past_onsets),
                    "corrected": served_probs(
                        name, year, day, corrected, threshold, past_onsets),
                    "era5_reference": served_probs(
                        name, year, day, ERA[name], threshold, past_onsets),
                }
                for horizon in (7, 14):
                    label = int(
                        onset is not None
                        and day < onset <= day + timedelta(days=horizon)
                    )
                    clim_pair = (
                        evolving_climatology(past_onsets, day, horizon), label)
                    clim[horizon].append(clim_pair)
                    belt_clim[DISTRICTS[name]["belt"]][horizon].append(clim_pair)
                    year_clim[year][horizon].append(clim_pair)
                    for variant in variants:
                        pair = (probs[variant][horizon], label)
                        pooled[horizon][variant].append(pair)
                        by_belt[DISTRICTS[name]["belt"]][horizon][variant].append(pair)
                        by_year[year][horizon][variant].append(pair)
                day += timedelta(days=1)
    result = {
        "eval_years": EVAL_YEARS,
        "pooled": {str(h): summarise(pooled[h], clim[h]) for h in (7, 14)},
        "by_belt": {
            belt: {str(h): summarise(by_belt[belt][h], belt_clim[belt][h])
                   for h in (7, 14)}
            for belt in sorted(by_belt)
        },
        "by_year": {
            str(year): {str(h): summarise(by_year[year][h], year_clim[year][h])
                        for h in (7, 14)}
            for year in EVAL_YEARS
        },
        "source_crossed_threshold_before_era_onset": crossed_early,
        "factors_by_eval_year": factors_by_year,
    }
    return result


def gate(result):
    checks = {}
    for horizon in ("7", "14"):
        pooled = result["pooled"][horizon]
        corrected, uncorrected = pooled["corrected"], pooled["uncorrected"]
        era = pooled["era5_reference"]
        checks[f"skill_{horizon}d_positive"] = corrected["skill_vs_climatology"] > 0
        checks[f"corrected_no_worse_{horizon}d"] = (
            corrected["brier"] <= uncorrected["brier"])
        checks[f"ece_{horizon}d"] = corrected["ece"] <= 0.10
        checks[f"era_degradation_{horizon}d"] = (
            corrected["brier"] <= 1.25 * era["brier"])
        checks[f"belt_floor_{horizon}d"] = all(
            result["by_belt"][belt][horizon]["corrected"]["skill_vs_climatology"]
            >= -0.02
            for belt in result["by_belt"]
        )
    return {"checks": checks, "passed": all(checks.values())}


def main():
    rows = bias_rows()
    result = backtest()
    result["bias_by_district"] = rows
    result["bias_by_belt"] = belt_bias(rows)
    result["gate"] = gate(result)
    result["source"] = {
        "historical": "Open-Meteo Historical Forecast API, models=best_match, "
                      "daily precipitation_sum, UTC, 2022-2025",
        "labels": "ERA5-defined onset, existing past-only district models",
        "correction": "district ERA/live May-Aug ratio shrunk 0.5 to belt, "
                      "clipped [0.25, 4.0], fit on prior years only",
    }
    with open(os.path.join(ROOT, "data", "live_validation.json"), "w") as f:
        json.dump(result, f, indent=1)
    serving = {
        "fit_years": [2022, 2023, 2024, 2025],
        "for_prediction_year": 2026,
        "method": result["source"]["correction"],
        "gate_passed": result["gate"]["passed"],
        "factors": correction_factors(2026),
    }
    with open(os.path.join(ROOT, "data", "live_correction.json"), "w") as f:
        json.dump(serving, f, indent=1)
    print(json.dumps({
        "pooled": result["pooled"],
        "by_belt": result["by_belt"],
        "by_year": result["by_year"],
        "bias_by_belt": result["bias_by_belt"],
        "crossed": result["source_crossed_threshold_before_era_onset"],
        "gate": result["gate"],
    }, indent=1))


if __name__ == "__main__":
    main()
