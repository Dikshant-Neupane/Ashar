# Live-source validation plan and gate (written before results)

Date: 2026-12-20. User zip is the main repo; its 52 shipped / 25 abstain
state supersedes the older local 54/23 state.

## Research findings that constrain the design

- Open-Meteo Historical Forecast API is a seamless series stitched from the
  initial hours of successive forecast runs and aligns with the Forecast API.
  It is the right historical analogue for the current `/api/live-weather`
  source, but coverage starts around 2021/2022 and model versions change.
  Source: https://open-meteo.com/en/docs/historical-forecast-api
- Therefore there is no honest 1991-2025 live-source refit. The long ERA5
  record remains the onset-label and climatology record. Live-source work can
  only estimate source bias and test issuance-time feature substitution over
  the short overlap.
- Best Match is not a frozen model. Pin `models=best_match` explicitly in
  both historical and live requests so the validated source is named, while
  disclosing that its composition can drift.
- Daily totals use UTC in both sources, matching the existing live endpoint.
  This is a modelling convention, not Nepal local-day rainfall.

## Plan

1. Download daily `precipitation_sum`, 2022-01-01 to 2025-12-31, Historical
   Forecast API, `models=best_match`, timezone UTC, for the 52 shipped
   district HQs. Store compressed with provenance and completeness checks.
2. Compare with ERA5 on identical dates: totals/ratio, mean bias, MAE,
   correlation, wet-day frequency, trailing-5 totals, and ERA5-threshold
   onset-date agreement. Report by district and belt.
3. Primary correction, fixed in advance: multiplicative ERA-equivalent
   scaling of live precipitation. For an evaluation year Y, each district
   factor is estimated only from live-source years before Y, shrunk toward
   its belt factor (district weight 0.5, belt weight 0.5), with factors
   clipped to [0.25, 4.0]. No same-year or future data in a factor.
4. Issuance-time backtest, evaluation years 2023-2025 (2022 is correction
   training only): issue on D, features use live-source rain through D-1,
   labels are the existing ERA5-defined onset in (D, D+7] and (D, D+14].
   Compare four served variants on identical waiting instances:
   climatology, uncorrected live features, corrected live features, and ERA5
   features (oracle-source reference, not deployable live). Existing
   past-only district model, blend, and calibration are reused; this is a
   source-transfer refit of the feature correction, not a claim that three
   seasons can retrain 52 district models.
5. Exploratory only: a pooled logistic refit on corrected features from
   prior live-source years. It cannot promote the dashboard by itself,
   because model selection on three correlated seasons would overfit.

## Critique of this plan

- Three evaluation seasons are few and districts within a season are
  correlated; instance count must not be presented as independent samples.
- Historical Forecast initial-hours stitching approximates, but does not
  exactly reproduce, what the live endpoint returned at each past issuance
  time. A prospective shadow season is still required for operational trust.
- ERA5 is the label definition, not station truth. Passing proves source
  transfer to the ERA5-defined target, not farmer-grade onset accuracy.
- Multiplicative correction cannot fix timing/placement errors or zero-rain
  misses. District factors from 1-3 seasons are noisy, hence belt shrinkage
  and clipping.
- Ship/abstain selection was itself post-hoc over 2011-2025; this backtest
  does not remove that selection bias.

## Promotion gate (all must pass)

Promote `/api/live-predict` into the main dashboard only if, for corrected
live features pooled over 2023-2025:

1. Data completeness: every shipped district has every requested day, no
   null/negative values, and live serving requests the same named source.
2. Brier skill vs evolving climatology is > 0 at both 7 and 14 days.
3. Corrected Brier is no worse than uncorrected Brier at both horizons.
4. ECE <= 0.10 at both horizons.
5. No shipped belt has skill < -0.02 at either horizon (small-sample guard
   against a pooled pass hiding a broken belt).
6. Corrected Brier is within 25% relative degradation of the ERA5-feature
   reference at both horizons.
7. Tests, including unseen/random inputs and source-failure abstention,
   pass; UI labels the result live-provisional, source, data-through date,
   and not farmer advice.

If any item fails, the dashboard stays historical/backtest and
`/api/live-predict` remains provisional/API-only with the failure stated.
Even on a pass, wording is "live-provisional monitor", never farmer advice,
until a prospective shadow season is scored.
