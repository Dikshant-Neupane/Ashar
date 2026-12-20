"""Ashar Window API + preview. Stdlib only at serving time.

Live semantics, stated plainly: this is a lag-aligned onset monitor.
A prediction for date D uses rainfall observed through D-1 and is
aligned to an issue on D. The archived ERA5 source is still published
with a lag, so this is not a live operational feed. Every waiting
response says so
(mode/as_of/data_through/available_live_same_evening).

The model for prediction year Y is fitted on years < Y only
(per-year models in data/models.json; critique fix 2026-12-19).
Final probability = 0.5*isotonic + 0.5*raw, raw = 0.5*logistic
+ 0.5*evolving climatology; the pooled isotonic map for year Y
was fit on out-of-fold predictions from years Y-10..Y-1 only.
52 of 77 districts ship; 21 mountain + 4 low-skill abstain.
No live ingestion or farmer-advice claim.
"""
import json
import math
import os
import sys
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
from ashar import (  # noqa: E402
    DEFAULT_DATA,
    DISTRICTS,
    calibrate,
    evolving_climatology,
    features,
    load_series,
    onset_day,
    resolve_district,
)
from live_data import fetch_daily_weather  # noqa: E402

ROOT = os.path.dirname(__file__)
SERIES = load_series(DEFAULT_DATA)
MODELS = json.load(open(os.path.join(ROOT, "data", "models.json")))
LIVE_CORRECTION = json.load(open(os.path.join(ROOT, "data", "live_correction.json")))
BLEND = MODELS["blend_model_weight"]
ARCHIVE_END = max(next(iter(SERIES.values())))
ARCHIVE_START = min(next(iter(SERIES.values())))


def logistic_p(entry, horizon, feats):
    m = entry["horizons"][str(horizon)]
    s = m["w"][0] + sum(
        m["w"][j + 1] * (feats[j] - m["mu"][j]) / m["sd"][j] for j in range(len(feats))
    )
    return 1 / (1 + math.exp(-max(-30, min(30, s))))


def predict(name, day):
    name = resolve_district(name)
    if name is None:
        return None
    meta = DISTRICTS[name]
    model = MODELS["districts"][name]
    base = {
        "district": name,
        "province": meta["province"],
        "belt": meta["belt"],
        "hq": meta["hq"],
        "date": day.isoformat(),
        "bias_flag": meta["bias_flag"],
    }
    if not model["ship"]:
        return {**base, "state": "abstain", "reason": model["reason"]}
    if day > ARCHIVE_END or day < ARCHIVE_START:
        return {**base, "state": "abstain",
                "reason": "Date outside available ERA5 archive."}
    year_model = model["by_year"].get(str(day.year))
    if year_model is None:
        return {**base, "state": "abstain",
                "reason": "No past-only model for this year (backtest models start 2011)."}
    if day < date(day.year, 5, 20):
        return {**base, "state": "pre-season",
                "reason": "Prediction season starts 20 May."}
    if day > date(day.year, 7, 20):
        onset = onset_day(SERIES[name], day.year, year_model["threshold_mm"])
        if onset and onset < day:
            return {**base, "state": "onset-already", "onset_date": onset.isoformat()}
        return {**base, "state": "abstain",
                "reason": "Outside prediction window (20 May to 20 Jul) and no onset recorded."}
    onset = onset_day(SERIES[name], day.year, year_model["threshold_mm"])
    if onset and onset < day:
        return {**base, "state": "onset-already", "onset_date": onset.isoformat()}
    feats = features(SERIES[name], day, year_model["threshold_mm"],
                     available_through=day - timedelta(days=1))
    # reconstruct onset dates in a non-leap year from season index
    # (20 May + index); None = no onset that past year
    past_onsets = [
        date(2001, 5, 20) + timedelta(days=idx) if idx is not None else None
        for idx in year_model["past_onset_season_index"]
    ]
    out = {
        **base,
        "state": "waiting",
        "skill": model["skill"],
        "trained_years": year_model["trained_years"],
        "mode": "lag-aligned-backtest",
        "as_of": "forecast issue date; rainfall observed through the prior day",
        "data_through": (day - timedelta(days=1)).isoformat(),
        "available_live_same_evening": False,
        "calibration": "pooled isotonic shrunk halfway to raw, fit on "
                       "out-of-fold predictions "
                       "from the 10 years before the prediction year",
    }
    probs = {}
    for h in (7, 14):
        clim = evolving_climatology(past_onsets, day, h)
        raw = BLEND * logistic_p(year_model, h, feats) + (1 - BLEND) * clim
        probs[h] = calibrate(raw, MODELS["calibration_by_year"][str(day.year)][str(h)])
        out[f"climatology_{h}d"] = round(clim, 3)
    out["p_onset_7d"] = round(probs[7], 3)
    out["p_onset_14d"] = round(max(probs[14], probs[7]), 3)
    median = date(day.year, 5, 20) + timedelta(
        days=int(year_model["median_onset_season_index"])
    )
    out["median_onset_date"] = median.isoformat()
    out["note"] = "ERA5-defined wet-spell onset probability. Not farmer advice."
    return out


def predict_live(name, day):
    """Apply the stored model to timely Open-Meteo rainfall.

    This path is intentionally provisional. The model was trained on ERA5,
    so the source must pass a historical bias and calibration comparison
    before this result replaces the archive-backed prediction.
    """
    name = resolve_district(name)
    if name is None:
        return None
    meta = DISTRICTS[name]
    model = MODELS["districts"][name]
    base = {"district": name, "province": meta["province"], "belt": meta["belt"],
            "date": day.isoformat(), "bias_flag": meta["bias_flag"]}
    if not model["ship"]:
        return {**base, "state": "abstain", "reason": model["reason"]}
    if day < date(day.year, 5, 20) or day > date(day.year, 7, 20):
        return {**base, "state": "abstain", "reason": "Live model is limited to 20 May–20 Jul."}
    if day != date.today():
        return {**base, "state": "abstain", "reason": "Live predictions are available for the current UTC date only."}
    year_model = model["by_year"].get(str(day.year))
    if year_model is None:
        return {**base, "state": "abstain", "reason": "No past-only model for this year."}
    if day.year != LIVE_CORRECTION["for_prediction_year"]:
        return {**base, "state": "abstain",
                "reason": "Live correction is fitted for "
                          f"{LIVE_CORRECTION['for_prediction_year']} only; refit required."}
    weather = fetch_daily_weather(meta["lat"], meta["lon"], day)
    factor = LIVE_CORRECTION["factors"][name]["factor"]
    live_series = {date.fromisoformat(row["date"]): row["precipitation_mm"] * factor
                   for row in weather["daily"]}
    observed_through = day - timedelta(days=1)
    observed = [live_series.get(day - timedelta(days=i)) for i in range(1, 6)]
    if all(v is not None for v in observed) and sum(observed) >= year_model["threshold_mm"]:
        return {**base, "state": "onset-already-provisional",
                "mode": "live-provisional", "source": weather["source"],
                "data_through": weather["observed_through"],
                "correction_factor": factor,
                "validation_status": "gate failed; API-only, not dashboard-promoted",
                "note": "Corrected live-source trailing rain already crossed "
                        "the ERA5-defined threshold. Not farmer advice."}
    try:
        feats = features(live_series, day, year_model["threshold_mm"],
                         available_through=observed_through)
    except KeyError as exc:
        raise ValueError(f"Live source did not provide enough history: {exc}") from exc
    past_onsets = [date(2001, 5, 20) + timedelta(days=idx) if idx is not None else None
                   for idx in year_model["past_onset_season_index"]]
    probs = {}
    for horizon in (7, 14):
        clim = evolving_climatology(past_onsets, day, horizon)
        raw = BLEND * logistic_p(year_model, horizon, feats) + (1 - BLEND) * clim
        probs[horizon] = calibrate(raw, MODELS["calibration_by_year"][str(day.year)][str(horizon)])
    return {**base, "state": "waiting", "mode": "live-provisional",
            "source": weather["source"], "source_url": weather["source_url"],
            "data_through": weather["observed_through"],
            "validation_status": "gate failed 2023-2025; API-only, not dashboard-promoted",
            "correction_factor": factor,
            "correction_fit_years": LIVE_CORRECTION["fit_years"],
            "climatology_7d": round(evolving_climatology(past_onsets, day, 7), 3),
            "climatology_14d": round(evolving_climatology(past_onsets, day, 14), 3),
            "trained_years": year_model["trained_years"],
            "p_onset_7d": round(probs[7], 3),
            "p_onset_14d": round(max(probs[14], probs[7]), 3)}


def district_list():
    rows = []
    for name, meta in sorted(DISTRICTS.items()):
        model = MODELS["districts"][name]
        rows.append({
            "name": name, "province": meta["province"], "belt": meta["belt"],
            "hq": meta["hq"], "lat": meta["lat"], "lon": meta["lon"],
            "ship": model["ship"], "bias_flag": meta["bias_flag"],
            "skill": model.get("skill"), "reason": model.get("reason"),
        })
    return rows


class Handler(BaseHTTPRequestHandler):
    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/health":
            shipped = sum(1 for m in MODELS["districts"].values() if m["ship"])
            return self.send_json({
                "status": "ok", "mode": "backtest-demo",
                "live": False, "live_dashboard_promoted": False,
                "live_gate_passed": LIVE_CORRECTION["gate_passed"],
                "semantics": "forecast issue date using rainfall observed through the prior day; archived ERA5 is not live",
                "districts": len(DISTRICTS), "shipped": shipped,
                "abstain": len(DISTRICTS) - shipped,
                "archive_start": ARCHIVE_START.isoformat(),
                "archive_end": ARCHIVE_END.isoformat(),
                "prediction_years": MODELS["prediction_years"],
            })
        if url.path == "/api/districts":
            return self.send_json(district_list())
        if url.path == "/api/live-weather":
            name = resolve_district(parse_qs(url.query).get("district", ["Bhaktapur"])[0])
            if name is None:
                return self.send_json({"error": "unknown district"}, 404)
            try:
                issue = parse_qs(url.query).get("date", [None])[0]
                weather = fetch_daily_weather(DISTRICTS[name]["lat"], DISTRICTS[name]["lon"], issue)
            except (OSError, ValueError) as exc:
                return self.send_json({"error": str(exc), "source": "Open-Meteo forecast API"}, 502)
            return self.send_json({"district": name, **weather})
        if url.path == "/api/live-predict":
            name = resolve_district(parse_qs(url.query).get("district", ["Bhaktapur"])[0])
            if name is None:
                return self.send_json({"error": "unknown district"}, 404)
            try:
                raw_day = parse_qs(url.query).get("date", [None])[0]
                day = date.fromisoformat(raw_day) if raw_day else date.today()
                result = predict_live(name, day)
            except (OSError, ValueError) as exc:
                return self.send_json({"error": str(exc), "mode": "live-provisional"}, 502)
            return self.send_json(result)
        if url.path == "/api/predict":
            q = parse_qs(url.query)
            name = q.get("district", ["Bhaktapur"])[0]
            try:
                day = date.fromisoformat(q.get("date", ["2025-06-10"])[0])
            except ValueError:
                return self.send_json({"error": "date must be YYYY-MM-DD"}, 400)
            result = predict(name, day)
            if result is None:
                return self.send_json({"error": "unknown district"}, 404)
            return self.send_json(result)
        if url.path in ("/web/hero.png", "/web/pagoda.png",
                        "/web/footer-ridge.png"):
            path = os.path.join(ROOT, "web", os.path.basename(url.path))
            body = open(path, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if url.path in ("/", "/index.html"):
            path = os.path.join(ROOT, "web", "index.html")
            body = open(path, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        return self.send_json({"error": "not found"}, 404)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8765"))
    print(f"Ashar Window preview on http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
