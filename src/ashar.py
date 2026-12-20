"""Ashar Window core.

Target (frozen 2026-12-19, gate decision):
  Onset day = first day on/after 20 May whose trailing 5-day ERA5
  precipitation total reaches the district threshold.
  This is observable at the end of that day, so the live state
  "onset has not happened yet" is known on a prediction day.
  The old definition (spell start + no 10-day dry spell in the
  next 30 days) needed future rain and is demoted to a
  retrospective quality label, never predicted.

Prediction semantics: a prediction for date D is as-of the END of
D and uses D's full daily ERA5 total. It is not a morning forecast
and ERA5 archive values are not available live that evening.

Thresholds are calibration constants compensating ERA5 bias,
tuned on past years only so median onset matches longitude
adjusted DHM timing (+4 days, completion vs spell start).
They are not physical rainfall amounts. The longitude slope
(0.875 d/degree) is an assumption, not a fitted DHM progression.

Critique fixes 2026-12-19 (see CRITIQUE.md): leap-safe season
index instead of day-of-year, undefined-onset years kept as
negative instances and in climatology denominators, Newton
logistic solver with real L2 (was 120 undertrained GD epochs,
l2 scaled by 1/n), served p14=max(p14,p7) is what walk_forward
scores, year-cluster bootstrap CI for skill, no id()-keyed caches
(id reuse could return another series' values), load_series
validates completeness instead of treating missing days as 0 mm.
"""
import json
import math
import os
import random
import statistics
from datetime import date, timedelta

ROOT = os.path.join(os.path.dirname(__file__), "..")
with open(os.path.join(ROOT, "data", "districts.json")) as _f:
    DISTRICTS = json.load(_f)
ALIASES = {
    "Kaski (Pokhara)": "Kaski", "Morang (Biratnagar)": "Morang",
    "Banke (Nepalgunj)": "Banke", "Kailali (Dhangadhi)": "Kailali",
    "Mustang (Jomsom)": "Mustang", "Pokhara": "Kaski",
    "Biratnagar": "Morang", "Nepalgunj": "Banke", "Dhangadhi": "Kailali",
}


def resolve_district(name):
    if name in DISTRICTS:
        return name
    if name in ALIASES:
        return ALIASES[name]
    lower = {n.lower(): n for n in DISTRICTS}
    return lower.get((name or "").strip().lower())

SEASON_START = (5, 20)
PREDICT_END = (7, 20)


def season_index(day):
    """Days since 20 May of the same year. Leap-safe, unlike tm_yday."""
    return (day - date(day.year, *SEASON_START)).days


def load_series(path):
    if str(path).endswith(".gz"):
        import gzip
        from datetime import timedelta as _td

        raw = json.load(gzip.open(path, "rt"))
        start = date.fromisoformat(raw["start"])
        out = {}
        for name, vals in raw["series"].items():
            if any(v is None or float(v) < 0 for v in vals):
                raise ValueError(f"{name}: bad precipitation value")
            out[name] = {start + _td(days=i): float(v) for i, v in enumerate(vals)}
            if raw.get("end") and max(out[name]).isoformat() != raw["end"]:
                raise ValueError(f"{name}: end date mismatch")
        return out
    raw = json.load(open(path))
    out = {}
    for name, data in raw.items():
        times = data["daily"]["time"]
        values = data["daily"]["precipitation_sum"]
        if len(times) != len(values) or not times:
            raise ValueError(f"{name}: time/value length mismatch")
        series = {}
        for t, v in zip(times, values):
            day = date.fromisoformat(t)
            if day in series:
                raise ValueError(f"{name}: duplicate date {t}")
            if v is None or float(v) < 0:
                raise ValueError(f"{name}: bad precipitation {v!r} on {t}")
            series[day] = float(v)
        days = sorted(series)
        if (days[-1] - days[0]).days != len(days) - 1:
            raise ValueError(f"{name}: missing days in series")
        out[name] = series
    return out


def trailing(series, day, days):
    """Sum of the `days` daily totals ending on `day` (inclusive).

    Missing days raise instead of silently counting as 0 mm.
    """
    total = 0.0
    for i in range(days):
        d = day - timedelta(days=i)
        if d not in series:
            raise KeyError(f"series missing {d}")
        total += series[d]
    return total


def _trailing5_season(series, year):
    """[(day, trailing5)] for 20 May..31 Aug of `year`."""
    rows = []
    day = date(year, *SEASON_START)
    end = date(year, 8, 31)
    while day <= end:
        rows.append((day, trailing(series, day, 5)))
        day += timedelta(days=1)
    return rows


def onset_day(series, year, threshold):
    """First day >=20 May with trailing 5-day total >= threshold.

    Note: the 20 May trailing window includes 16-19 May rain, so a
    20 May onset means the spell started pre-season. Such years
    contribute no waiting instances (see CRITIQUE.md).
    """
    for day, total in _trailing5_season(series, year):
        if total >= threshold:
            return day
    return None


def tune_threshold(series, years, lon):
    """Past years only. Median onset near DHM timing + 4d completion.

    Target: 13 June is season_index 24; +4d completion, plus the
    assumed east-to-west slope. Matching the median is the only
    criterion, so this cannot validate the onset definition.
    """
    target = 24 + (88 - lon) * 0.875 + 4
    seasons = {y: _trailing5_season(series, y) for y in years}
    best = None
    for th in range(20, 321, 5):
        ok = []
        for y in years:
            onset = next((d for d, t in seasons[y] if t >= th), None)
            if onset:
                ok.append(season_index(onset))
        if len(ok) < len(years) * 0.8:
            continue
        score = abs(statistics.median(ok) - target) + (len(years) - len(ok)) * 10
        if best is None or score < best[0]:
            best = (score, th)
    if best is None:
        raise ValueError("no threshold defines onset in >=80% of years")
    return best[1]


def features(series, day, threshold, available_through=None):
    # trailing5/threshold is the onset-defining variable itself:
    # much of the skill is threshold-crossing persistence (nowcast),
    # not weather prediction. Disclosed in CRITIQUE.md.
    # A forecast issued on `day` must not consume rainfall from `day`.
    # Keeping the observation cutoff explicit prevents accidental same-day
    # leakage when this function is reused by training or serving code.
    observed = available_through or (day - timedelta(days=1))
    return [
        (season_index(day) - 30) / 30.0,
        trailing(series, observed, 3) / threshold,
        trailing(series, observed, 5) / threshold,
        trailing(series, observed, 7) / threshold,
        trailing(series, observed, 14) / threshold,
    ]


def instances(series, years, threshold, horizon):
    """(features, label, day) for waiting days, label = onset in (day, day+h].

    Years with no onset by 31 Aug are kept: every waiting day is a
    true negative. Dropping them (old behaviour) removed dry years
    and inflated skill.
    """
    rows = []
    for year in years:
        onset = onset_day(series, year, threshold)
        day = date(year, *SEASON_START)
        end = date(year, *PREDICT_END)
        if onset is not None:
            end = min(end, onset - timedelta(days=1))
        while day <= end:
            label = 1 if onset is not None and day < onset <= day + timedelta(days=horizon) else 0
            rows.append((features(series, day, threshold), label, day))
            day += timedelta(days=1)
    return rows


def evolving_climatology(past_onsets, day, horizon, alpha=1.0):
    """P(onset in (day, day+h] | onset > day) from past years, smoothed.

    `past_onsets` may contain None (no onset by 31 Aug): those years
    are still "alive" and belong in the denominator.
    """
    idx = season_index(day)
    alive = [o for o in past_onsets if o is None or season_index(o) > idx]
    hits = [o for o in alive if o is not None and season_index(o) <= idx + horizon]
    return (len(hits) + alpha * 0.1) / (len(alive) + alpha)


def static_climatology(past_onsets, day, horizon, alpha=1.0):
    idx = season_index(day)
    hits = [
        o for o in past_onsets
        if o is not None and idx < season_index(o) <= idx + horizon
    ]
    return (len(hits) + alpha * 0.1) / (len(past_onsets) + alpha)


def _solve(a, b):
    """Gaussian elimination with partial pivoting. a: n x n, b: n."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            raise ValueError("singular Hessian")
        m[col], m[piv] = m[piv], m[col]
        for r in range(n):
            if r != col:
                f = m[r][col] / m[col][col]
                for c in range(col, n + 1):
                    m[r][c] -= f * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


class Logistic:
    """L2 logistic regression, Newton/IRLS to convergence.

    l2 is the penalty on standardized weights (not scaled by 1/n).
    Trailing-window features are collinear; L2 keeps weights sane.
    """

    def __init__(self, l2=1.0, max_iter=50, tol=1e-9):
        self.l2, self.max_iter, self.tol = l2, max_iter, tol
        self.w = None
        self.mu = None
        self.sd = None
        self.converged = False

    def fit(self, X, y):
        n, d = len(X), len(X[0])
        self.mu = [sum(r[j] for r in X) / n for j in range(d)]
        self.sd = [
            math.sqrt(sum((r[j] - self.mu[j]) ** 2 for r in X) / n) or 1.0
            for j in range(d)
        ]
        Z = [[1.0] + [(r[j] - self.mu[j]) / self.sd[j] for j in range(d)] for r in X]
        w = [0.0] * (d + 1)
        for _ in range(self.max_iter):
            grad = [0.0] * (d + 1)
            hess = [[0.0] * (d + 1) for _ in range(d + 1)]
            for z, yi in zip(Z, y):
                s = max(-30.0, min(30.0, sum(wj * zj for wj, zj in zip(w, z))))
                p = 1 / (1 + math.exp(-s))
                r = p - yi
                v = p * (1 - p)
                for j in range(d + 1):
                    grad[j] += r * z[j]
                    for k in range(j, d + 1):
                        hess[j][k] += v * z[j] * z[k]
            for j in range(d + 1):
                for k in range(j):
                    hess[j][k] = hess[k][j]
                if j:
                    grad[j] += self.l2 * w[j]
                    hess[j][j] += self.l2
            step = _solve(hess, grad)
            w = [wj - sj for wj, sj in zip(w, step)]
            if max(abs(sj) for sj in step) < self.tol:
                self.converged = True
                break
        self.w = w
        return self

    def predict(self, x):
        z = [(x[j] - self.mu[j]) / self.sd[j] for j in range(len(x))]
        s = self.w[0] + sum(self.w[j + 1] * z[j] for j in range(len(z)))
        return 1 / (1 + math.exp(-max(-30, min(30, s))))


def fit_isotonic(pairs):
    """Isotonic recalibration map (pool-adjacent-violators).

    Returns [(p_hi, value), ...]: for a raw p, the calibrated
    value is the first block whose p_hi >= p. `pairs` must be
    out-of-fold predictions; fitting on in-sample probabilities
    calibrates to the training fit, not to live error.

    Chosen over Platt on the 2011-2018 selection period and
    confirmed 2019-2025 (scripts/calibration_variants.py): pooled
    Platt made Brier worse (skill +0.074/+0.044 raw -> +0.068/
    +0.036), because the miscalibration pattern is non-logistic
    (mid bins under-confident, 0.1-0.3 over-confident). Served
    probability shrinks the isotonic map halfway back to raw,
    0.5*isotonic + 0.5*raw, as a guard against isotonic overfit
    and calibration drift; that variant was best or tied on
    selection skill and confirmed best.
    """
    blocks = []  # [p_lo, p_hi, label_sum, n]
    for p, y in sorted(pairs):
        blocks.append([p, p, float(y), 1])
        while len(blocks) >= 2 and (
            blocks[-2][2] / blocks[-2][3] > blocks[-1][2] / blocks[-1][3]
        ):
            b = blocks.pop()
            a = blocks.pop()
            blocks.append([a[0], b[1], a[2] + b[2], a[3] + b[3]])
    return [(b[1], b[2] / b[3]) for b in blocks]


def apply_isotonic(p, breakpoints):
    for hi, value in breakpoints:
        if p <= hi:
            return value
    return breakpoints[-1][1]


def calibrate(p, breakpoints):
    """Served recalibration: isotonic shrunk halfway to raw."""
    return 0.5 * apply_isotonic(p, breakpoints) + 0.5 * p


def brier(pairs):
    return sum((p - y) ** 2 for p, y in pairs) / len(pairs)


def auc(pairs):
    """Rank AUC with tie-averaged ranks, O(n log n)."""
    ordered = sorted(pairs)
    rank_sum_pos, npos, i = 0.0, 0, 0
    while i < len(ordered):
        j = i
        while j + 1 < len(ordered) and ordered[j + 1][0] == ordered[i][0]:
            j += 1
        avg_rank = (i + j) / 2 + 1
        for k in range(i, j + 1):
            if ordered[k][1] == 1:
                rank_sum_pos += avg_rank
                npos += 1
        i = j + 1
    nneg = len(ordered) - npos
    if not npos or not nneg:
        return None
    return (rank_sum_pos - npos * (npos + 1) / 2) / (npos * nneg)


def _skill_ci_by_year(per_year, reps=2000, seed=20261219):
    """Cluster bootstrap over eval years (daily instances within a
    district-year, and districts within a year, are correlated, so
    n instances is not n independent samples)."""
    years = sorted(per_year)
    rng = random.Random(seed)
    skills = []
    for _ in range(reps):
        model, clim = [], []
        for _ in years:
            m, c = per_year[rng.choice(years)]
            model += m
            clim += c
        skills.append(1 - brier(model) / brier(clim))
    skills.sort()
    return [skills[int(0.025 * reps)], skills[int(0.975 * reps)]]


def walk_forward(all_series, eval_years=range(2011, 2026), horizons=(7, 14)):
    """Thresholds, climatology and model use past years only, per eval year.

    Scores the served probabilities: p14 is max(raw p14, p7), the
    same monotonicity fix app.py applies. (Previously the gate
    scored raw p14 while the app served the max.)
    """
    results = {h: {"model": [], "evolving": [], "static": []} for h in horizons}
    per_year = {h: {} for h in horizons}
    by_belt = {}
    thresholds = {}
    for name, meta in DISTRICTS.items():
        if meta["abstain"] or name not in all_series:
            continue
        series = all_series[name]
        for year in eval_years:
            past = list(range(1991, year))
            th = tune_threshold(series, past, meta["lon"])
            thresholds.setdefault(name, {})[year] = th
            past_onsets = [onset_day(series, y, th) for y in past]  # keep None
            models = {}
            for h in horizons:
                train = instances(series, past, th, h)
                models[h] = Logistic().fit([r[0] for r in train], [r[1] for r in train])
            # waiting days are horizon-independent; label per horizon
            onset = onset_day(series, year, th)
            day = date(year, *SEASON_START)
            end = date(year, *PREDICT_END)
            if onset is not None:
                end = min(end, onset - timedelta(days=1))
            while day <= end:
                feats = features(series, day, th)
                p = {h: models[h].predict(feats) for h in horizons}
                if 7 in p and 14 in p:
                    p[14] = max(p[14], p[7])
                for h in horizons:
                    label = 1 if onset is not None and day < onset <= day + timedelta(days=h) else 0
                    rec = {
                        "model": (p[h], label),
                        "evolving": (evolving_climatology(past_onsets, day, h), label),
                        "static": (static_climatology(past_onsets, day, h), label),
                    }
                    for k, v in rec.items():
                        results[h][k].append(v)
                        by_belt.setdefault((meta["belt"], h, k), []).append(v)
                    bucket = per_year[h].setdefault(year, ([], []))
                    bucket[0].append(rec["model"])
                    bucket[1].append(rec["evolving"])
                day += timedelta(days=1)
    summary = {}
    for h in horizons:
        summary[h] = {
            k: {"brier": brier(v), "auc": auc(v), "n": len(v)}
            for k, v in results[h].items()
        }
        summary[h]["skill_vs_evolving"] = (
            1 - summary[h]["model"]["brier"] / summary[h]["evolving"]["brier"]
        )
        summary[h]["skill_vs_static"] = (
            1 - summary[h]["model"]["brier"] / summary[h]["static"]["brier"]
        )
        summary[h]["skill_ci95_year_cluster"] = _skill_ci_by_year(per_year[h])
        bins = []
        pairs = results[h]["model"]
        for lo in [i / 10 for i in range(10)]:
            sel = [(p, y) for p, y in pairs if lo <= p < lo + 0.1]
            if sel:
                bins.append(
                    {
                        "bin": f"{lo:.1f}-{lo + 0.1:.1f}",
                        "n": len(sel),
                        "mean_pred": sum(p for p, _ in sel) / len(sel),
                        "observed": sum(y for _, y in sel) / len(sel),
                    }
                )
        summary[h]["calibration"] = bins
        summary[h]["ece"] = sum(
            b["n"] * abs(b["mean_pred"] - b["observed"]) for b in bins
        ) / len(pairs)
    belts = {}
    for (belt, h, k), v in sorted(by_belt.items()):
        belts.setdefault(f"{belt}/{h}d", {})[k] = brier(v)
    for key, v in belts.items():
        v["skill_vs_evolving"] = 1 - v["model"] / v["evolving"]
    return summary, belts, thresholds


DEFAULT_DATA = os.path.join(ROOT, "data", "era5_daily.json.gz")
