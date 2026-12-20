"""Calibration variant selection, from cached OOF records.

Run after validate77.py (which writes data/oof_records.json.gz).
Variants are compared on a selection period (2011-2018) and a
confirmation period (2019-2025); every map for year Y is fit only
on out-of-fold records from years before Y. Result 2026-12-19:
pooled Platt (10y) made Brier worse in both periods; pooled
isotonic shrunk halfway to raw (10y) was best/tied on selection
skill and confirmed best, so it ships. Full table in
VALIDATION77.md.
"""
import gzip
import json
import math
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
from ashar import apply_isotonic, brier, fit_isotonic  # noqa: E402

records = json.load(
    gzip.open(os.path.join(ROOT, "data", "oof_records.json.gz"), "rt")
)


def ece(pairs):
    total = 0.0
    for i in range(10):
        sel = [(p, y) for p, y in pairs if i / 10 <= p < (i + 1) / 10]
        if sel:
            total += len(sel) * abs(
                sum(p for p, _ in sel) / len(sel)
                - sum(y for _, y in sel) / len(sel)
            )
    return total / len(pairs)


def fit_platt(pairs, ridge=1.0):
    """Rejected variant, kept only to reproduce the comparison."""
    def logit(p):
        p = min(1 - 1e-6, max(1e-6, p))
        return math.log(p / (1 - p))

    xs = [logit(p) for p, _ in pairs]
    ys = [y for _, y in pairs]
    a, b = 1.0, 0.0
    for _ in range(50):
        ga, gb = ridge * (a - 1), ridge * b
        haa = hbb = ridge
        hab = 0.0
        for x, y in zip(xs, ys):
            p = 1 / (1 + math.exp(-max(-30, min(30, a * x + b))))
            r, v = p - y, p * (1 - p)
            ga += r * x
            gb += r
            haa += v * x * x
            hab += v * x
            hbb += v
        det = haa * hbb - hab * hab
        da = (hbb * ga - hab * gb) / det
        db = (haa * gb - hab * ga) / det
        a, b = a - da, b - db
        if max(abs(da), abs(db)) < 1e-10:
            break
    return a, b


def make(kind, window=10, shrink=1.0):
    cache = {}

    def apply_for(year, h):
        if (year, h) in cache:
            return cache[(year, h)]
        train = [r for r in records if year - window <= r["year"] < year]
        pairs = [(r[f"blend{h}"], r[f"label{h}"]) for r in train]
        if kind == "raw":
            f = lambda p, r: p  # noqa: E731
        elif kind == "platt":
            a, b = fit_platt(pairs)
            a, b = 1 + shrink * (a - 1), shrink * b
            f = lambda p, r, a=a, b=b: 1 / (  # noqa: E731
                1 + math.exp(-max(-30, min(30, a * math.log(
                    min(1 - 1e-6, max(1e-6, p))
                    / (1 - min(1 - 1e-6, max(1e-6, p)))) + b)))
            )
        elif kind == "isotonic":
            bp = fit_isotonic(pairs)
            f = lambda p, r, bp=bp: apply_isotonic(p, bp)  # noqa: E731
        elif kind == "isotonic_shrunk":
            bp = fit_isotonic(pairs)
            f = lambda p, r, bp=bp: 0.5 * apply_isotonic(p, bp) + 0.5 * p  # noqa: E731
        cache[(year, h)] = f
        return f

    return apply_for


def score(apply_for, lo, hi):
    out = []
    for h in (7, 14):
        pairs, clim = [], []
        for r in records:
            if not lo <= r["year"] <= hi:
                continue
            c7 = apply_for(r["year"], 7)(r["blend7"], r)
            c14 = max(apply_for(r["year"], 14)(r["blend14"], r), c7)
            pairs.append(((c7 if h == 7 else c14), r[f"label{h}"]))
            clim.append((r[f"clim{h}"], r[f"label{h}"]))
        out.append(f"{h}d skill={1 - brier(pairs) / brier(clim):+.3f} ece={ece(pairs):.3f}")
    return " ".join(out)


if __name__ == "__main__":
    for name, apply_for in [
        ("raw", make("raw")),
        ("platt w10", make("platt")),
        ("platt w10 shrink0.5", make("platt", shrink=0.5)),
        ("isotonic w10", make("isotonic")),
        ("isotonic_shrunk w10 (shipped)", make("isotonic_shrunk")),
        ("isotonic_shrunk w5", make("isotonic_shrunk", window=5)),
    ]:
        print(f"{name:32s} sel11-18: {score(apply_for, 2011, 2018)}"
              f" | conf19-25: {score(apply_for, 2019, 2025)}"
              f" | all: {score(apply_for, 2011, 2025)}")
