"""Sample-district gate: logistic-only walk-forward, 8 districts.

The shipped product blends logistic with climatology and is
validated on all 77 districts in scripts/validate77.py; this gate
is the original narrowed-build decision check on the sample.
"""
import json
import sys

sys.path.insert(0, "src")
from ashar import DEFAULT_DATA, load_series, walk_forward

SAMPLE = ["Kathmandu", "Bhaktapur", "Kaski", "Chitwan",
          "Jhapa", "Morang", "Banke", "Kailali"]
all_series = load_series(DEFAULT_DATA)
series = {name: all_series[name] for name in SAMPLE}
summary, belts, thresholds = walk_forward(series)
out = {"summary": summary, "belts": belts, "thresholds": thresholds}
json.dump(out, open("gate-results.json", "w"), indent=1, default=str)
for h in (7, 14):
    s = summary[h]
    print(
        f"{h}d n={s['model']['n']} model Brier {s['model']['brier']:.4f} "
        f"AUC {s['model']['auc']:.3f} | evolving {s['evolving']['brier']:.4f} "
        f"AUC {s['evolving']['auc']:.3f} | static {s['static']['brier']:.4f} | "
        f"skill vs evolving {s['skill_vs_evolving']:+.3f} "
        f"CI95 {s['skill_ci95_year_cluster']} ECE {s['ece']:.3f}"
    )
    print(" calibration:", [(b["bin"], b["n"], round(b["mean_pred"], 2), round(b["observed"], 2)) for b in s["calibration"]])
for k, v in belts.items():
    print(k, {kk: round(vv, 4) for kk, vv in v.items()})
