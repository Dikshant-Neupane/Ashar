# Ashar Window gate (2026-12-19): PASS, narrowed build

## Target fix (frozen before scoring)
Old label needed 30 future days (no dry spell after spell start),
so live state was unobservable. New target: onset day = first day
on/after 20 May whose trailing 5-day ERA5 total reaches the
district threshold. Observable that evening; "not yet onset" is
known on a prediction day. Dry-spell quality is retrospective
only, never predicted.

## Walk-forward evaluation (re-run after critique fixes, CRITIQUE.md)
Eval years 2011-2025, 8 sample districts at headquarters
(Kathmandu, Bhaktapur, Kaski, Chitwan, Jhapa, Morang, Banke,
Kailali), logistic only (shipped product blends with climatology,
validated in VALIDATION77.md). Per eval year, thresholds,
climatology and model use past years only; undefined-onset years
kept as negatives; served p14 = max(p14, p7) is what is scored.
Daily instances 20 May-20 Jul before onset, n=3,681 per horizon,
correlated within district-year (not independent samples).

| Horizon | Model Brier | Evolving clim. | Static clim. | Skill vs evolving | 95% CI (year cluster) | AUC | ECE |
|---|---:|---:|---:|---:|---|---:|---:|
| 7d | 0.1289 | 0.1411 | 0.1723 | +0.086 | [0.042, 0.137] | 0.814 | 0.029 |
| 14d | 0.1593 | 0.1724 | 0.2507 | +0.076 | [0.017, 0.136] | 0.846 | 0.075 |

Calibration: mid/high bins under-confident (e.g. 14d bin 0.7-0.8
predicted 0.75, observed 0.90); 0.2-0.4 bins over-confident.
"Calibrated" is approximate; see CRITIQUE.md.

## Verdict
Skill > 0 both horizons, CI excludes 0: build narrowed product.
Kill rule was skill <= 0; it did not fire.

## Honest limits
- Sample gate only; 77-district validation in VALIDATION77.md.
- ERA5 is reanalysis, not station rain; thresholds are
  calibration constants, not physical rainfall.
- Backtest/demo mode only; no live ingestion, ERA5 latency ignored.
- Skill is largely threshold-crossing persistence, not weather
  forecasting. Full flaw list in CRITIQUE.md.
