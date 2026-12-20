# Ashar Window

Probability that an ERA5-defined monsoon wet spell starts in a
Nepal district within the next 7 / 14 days, approximately
calibrated pooled across districts (see VALIDATION77.md).

Onset = first day on/after 20 May whose trailing 5-day ERA5
precipitation total reaches a district threshold. Observable
in archive data, with no future-rain condition. Thresholds are calibration
constants compensating ERA5 bias, not physical rainfall.
Final probability = 0.5*isotonic + 0.5*raw, where raw =
0.5 * logistic model + 0.5 * evolving climatology and the pooled
isotonic recalibration map for prediction year Y is fit only on
out-of-fold predictions from years Y-10..Y-1 (variant selection
in VALIDATION77.md).
Serving models are per prediction year, fitted on past years
only. Critique and remaining flaws: CRITIQUE.md.

Scope: all 77 districts covered, 52 shipped, 25 abstain
(21 mountain where ERA5 amounts are not credible, plus districts
with no demonstrated skill after lag-aligned validation). Hill, valley
and inner-Terai districts carry an ERA5 bias flag.
Not farmer advice.

## Live semantics (read before quoting a probability)

This is a lag-aligned historical monitor, not a live feed. A prediction for
date D uses rainfall observed through D-1 and is aligned to an issue on D
(API: `mode`, `as_of`, `data_through`,
`available_live_same_evening: false`). ERA5 archive values are
published with a lag, so a live deployment still needs a timely station
or forecast feed and a fresh issuance-time validation. The 2026 model
entry (trained 1991-2025, calibration fit on 2016-2025
out-of-fold predictions) is ready for such a season, but no live
ingestion exists yet.

Walk-forward 2011-2025, past years only, n=24,966/horizon:
Brier skill vs evolving climatology +0.051 (7d), +0.043 (14d),
AUC 0.785 / 0.819. Every shipped belt
positive both horizons.
See VALIDATION77.md; sample-district gate in GATE.md.

Run preview: `python3 app.py` then http://127.0.0.1:8765
API: `/api/predict?district=Bhaktapur&date=2025-06-10`,
`/api/districts`, `/api/live-weather?district=Bhaktapur`,
`/api/live-predict?district=Bhaktapur`, `/health`.
The live-weather endpoint reads Open-Meteo's forecast API
(models=best_match) and returns recent daily precipitation plus next-day
forecast probability. Bias validation against ERA5 is complete for
2022-2025 and the predefined promotion gate FAILED (valley 7d skill
-0.116; corrected 14d Brier slightly worse than uncorrected), so
`/api/live-predict` remains provisional/API-only with district/belt
correction applied, and the dashboard stays historical. See
LIVE_VALIDATION.md.
Serving is stdlib only; models
precomputed in `data/models.json`.
Tests: `python3 -m unittest discover -s tests`
Rebuild data/models (numpy, build-time only):
`python3 scripts/geocode_hq.py`,
`python3 scripts/fetch_era5_77.py`,
`python3 scripts/validate77.py`,
`python3 scripts/build_models.py`,
`python3 scripts/calibration_variants.py` (variant table),
`python3 scripts/fetch_live_history.py`, `python3 scripts/validate_live.py`

Data: Open-Meteo ERA5 archive at district headquarters,
1991-2025, CC BY 4.0, free tier non-commercial, attribution
required. ERA5 is reanalysis, not station rain. Neighbouring
districts sometimes share one ERA5 grid cell (69 unique cells).
