# Live-source validation (2026-12-20)

## Verdict: gate failed, do not promote to dashboard

The user-updated zip is the main repo: **52 shipped, 25 abstain**. The
predefined gate in `LIVE_VALIDATION_PLAN.md` was written before results.
Corrected live features have positive pooled skill, but fail two checks:

- Valley belt 7-day skill **-0.116** (gate floor -0.02). ERA5 features also
  fail there in 2023-2025 (-0.179), so this is partly a three-season,
  three-district climatology anomaly, not only source transfer.
- Corrected 14-day Brier **0.137375** is slightly worse than uncorrected
  **0.137162**.

Therefore `/api/live-predict` stays provisional/API-only and the dashboard
stays historical/backtest. No push or deploy was done.

## Data

- Historical Forecast API, `models=best_match`, daily `precipitation_sum`,
  UTC, 2022-01-01 to 2025-12-31, 52 shipped district HQs, 1,461 days each,
  no null/negative values. File: `data/live_history_daily.json.gz`.
- Historical Forecast is stitched from initial hours of successive runs and
  aligns with the Forecast API; coverage starts around 2021/2022 and model
  versions change. It approximates past live issuance, it does not exactly
  replay what the endpoint returned then.
- Labels remain ERA5-defined onset. Passing would prove transfer to that
  target, not station-truth or farmer-grade accuracy.

## Bias vs ERA5, May-Aug 2022-2025

| Belt | Districts | Live/ERA total | Median district ratio | Mean MAE mm/day | Median corr. | Median onset diff |
|---|---:|---:|---:|---:|---:|---:|
| hill | 25 | 0.728 | 0.726 | 9.86 | 0.535 | +2 d |
| inner-terai | 7 | 0.755 | 0.660 | 8.20 | 0.460 | +0.5 d |
| terai | 17 | 1.191 | 1.200 | 6.79 | 0.545 | -4 d |
| valley | 3 | 0.932 | 0.929 | 9.12 | 0.524 | +5.5 d |

District live/ERA ratios range 0.462 (Rolpa) to 1.556 (Udayapur); median
0.902. Daily correlation ranges 0.366 (Syangja) to 0.663 (Siraha). The
source is much drier than ERA5 in hills and wetter in Terai, so uncorrected
ERA5 thresholds are not transferable. Full district table:
`data/live_validation.json`.

## Correction / refit

Primary correction was fixed in advance: multiply live rain by a district
ERA/live May-Aug ratio shrunk 0.5 toward its belt ratio, clipped
[0.25, 4.0], fit only on years before the evaluation year. Serving factors
for 2026 are fit on 2022-2025 (`data/live_correction.json`, factors
0.788-1.769) and now applied by `/api/live-predict`.

This is a source-transfer refit, not a 52-district retrain: three overlap
seasons cannot honestly retrain district models or climatology. A pooled
refit selected on the same three seasons would overfit and was not used
for promotion.

## Issuance-time backtest, 2023-2025

Issue D, features through D-1, identical waiting instances, n=5,556 per
horizon (correlated district-days, not independent samples).

| Horizon | Variant | Brier | Skill vs clim. | AUC | ECE |
|---|---|---:|---:|---:|---:|
| 7d | climatology | 0.112379 | 0 | 0.853 | 0.053 |
| 7d | uncorrected live | 0.106223 | +0.055 | 0.882 | 0.059 |
| 7d | corrected live | 0.104865 | +0.067 | 0.885 | 0.064 |
| 7d | ERA5 reference | 0.103878 | +0.076 | 0.889 | 0.068 |
| 14d | climatology | 0.145517 | 0 | 0.870 | 0.085 |
| 14d | uncorrected live | 0.137162 | +0.057 | 0.892 | 0.094 |
| 14d | corrected live | 0.137375 | +0.056 | 0.894 | 0.100 |
| 14d | ERA5 reference | 0.137081 | +0.058 | 0.894 | 0.100 |

Correction helps 7d, is neutral/slightly harmful at 14d, and corrected
Brier is within 1% of ERA5 reference both horizons. Belt corrected skill:
hill +0.068/+0.034, inner-terai +0.130/+0.148, terai +0.067/+0.052,
valley -0.116/+0.021. Corrected source had already crossed the ERA5
threshold before ERA5 onset on 237/5,556 waiting instances (uncorrected
262), so live serving now returns `onset-already-provisional` in that state.

## What would change the verdict

1. A prospective shadow season (2026) issued daily and scored after ERA5
   labels arrive, with no tuning during the season.
2. More overlap years, or a pinned single model with longer archive, then
   re-run the same gate without moving thresholds after seeing results.
3. Station/DHM onset labels if the claim ever moves beyond ERA5-defined.

Reproduce: `python3 scripts/fetch_live_history.py`,
`python3 scripts/validate_live.py`.
