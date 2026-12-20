# Ashar Window critique (2026-12-19): mistakes found, fixed, remaining

## Lag-aligned serving update

The serving and validation pipeline now uses rainfall observed through D-1
for a forecast issued on D. The previous same-day ERA5 feature path was
replaced and models were rebuilt. The lag-aligned validation ships 52
districts and abstains in 25. ERA5 remains an archive source, so this is
still not a live operational feed.

Asked: did we make mistakes, is the algorithm proper, is everything
done properly? Short answer: the walk-forward evaluation was mostly
sound, but serving leaked, several evaluation details were wrong,
and calibration was imperfect (fixed later the same day, item 11).
Fixes below are in code with regression tests (18 tests pass).

## Mistakes found and fixed

1. **Serving leakage (worst).** The app fitted threshold, model and
   climatology on 1991-2025 and served backtest dates with it:
   Bhaktapur climatology was identical for 2015-06-10 and
   2025-06-10 (0.263), i.e. a 2015 prediction used 2016-2025 data.
   Fix: per-prediction-year models in `data/models.json`, fitted on
   years < prediction year only; response carries `trained_years`.
   2026 entry is the final 1991-2025 model for a future live season.
2. **Undefined-onset years dropped.** `instances()` skipped years
   with no onset by 31 Aug and climatology dropped them from the
   denominator, removing dry years and inflating skill. In the
   current data this rarely bites (0/1960 non-mountain
   district-years undefined at full-period thresholds) but it was
   wrong in principle and would bite at higher thresholds. Fixed
   in core, validate77 and build_models (None kept).
3. **Served probability was not the scored probability.** App
   served p14 = max(p14, p7); gate/validation scored raw p14.
   Both evaluations now score the served max() version.
4. **Undertrained logistic.** 120 full-batch GD epochs, L2 scaled
   by 1/n (effectively unregularized), no convergence check, exp
   overflow possible in fit. Replaced with Newton/IRLS to
   convergence, L2 = 1.0 on standardized weights (same penalty
   scale as validate77's numpy solver, which previously differed
   from the sample-gate solver). Trailing 3/5/7/14 features are
   collinear; L2 is what keeps weights sane.
5. **Leap-year off-by-one.** Day-of-year features/climatology/
   threshold target shifted by one day in leap years. Replaced
   with season index (days since 20 May). build_models had
   reintroduced tm_yday for past onsets; fixed to season index.
6. **No uncertainty on skill.** n=24,966 daily instances are
   correlated within district-year and across districts in a year.
   Added year-cluster bootstrap CI: pooled skill 7d +0.074
   [0.057, 0.093], 14d +0.044 [0.026, 0.062]. Skill is real but
   the effective sample is ~15 years, not 25k.
7. **Blend-weight claim unverified.** "Chosen 2011-2018" had no
   code behind it. validate77 now emits `blend_weight_check`:
   weight 0.5 is best on average across horizons in 2011-2018
   (7d +0.060, 14d +0.029); 0.75 is better in 2019-2025
   (+0.104/+0.066). Keeping 0.5 is defensible shrinkage, but it
   is not optimal on the confirmation period; do not retune on
   2019-2025 and still call it confirmation.
8. **Crashes / nonsense outside archive.** predict(1980) raised
   KeyError; pre-2011 dates now abstain (no past-only model),
   out-of-archive abstains. Missing days in a series raised
   instead of silently counting as 0 mm; load_series validates
   null/negative/duplicate/missing/end-date in both formats.
9. **id()-keyed caches** for trailing/onset could return another
   series' values after id reuse in a long-running server.
   Removed; threshold tuning precomputes the season once instead.
10. **Prediction semantics unstated.** A prediction for date D
    uses D's full daily ERA5 total (end-of-day as-of), and ERA5
    archive values are not available live that evening. Now
    stated in app docstring and every waiting response (`as_of`).
    Backtest skill therefore overstates live skill.

11. **Calibration (fixed after the first critique pass).** Raw
    blend ECE was 0.034/0.061. Cross-fitted recalibration inside
    the walk-forward is now done: pooled isotonic map per horizon
    fit only on out-of-fold predictions from years Y-10..Y-1,
    served shrunk halfway to raw. Variant choice on 2011-2018,
    confirmed 2019-2025 (scripts/calibration_variants.py): pooled
    Platt was tried first and rejected, it made Brier worse in
    both periods (all-period skill +0.068/+0.036 vs raw
    +0.074/+0.044) because the miscalibration is non-logistic and
    drifts. Shipped variant: skill +0.078/+0.052, ECE 0.026/0.042.
    Still approximate: 14d bins 0.2-0.4 over-predict (mixture
    effect a monotonic map cannot fix).

## Remaining flaws, not fixed (disclose, do not claim away)
- **Skill is largely threshold-crossing persistence.** The
  trailing-5d/threshold feature is the onset-defining variable:
  the model mostly nowcasts "rain already falling will cross the
  line within a week", plus climatology. It is not weather
  forecasting and uses no forecast inputs. Legitimate, but say so.
- **Threshold definition is circular as validation.** Thresholds
  are tuned so median onset matches an assumed DHM date plus an
  assumed longitude slope (0.875 d/degree, not fitted, altitude
  ignored). Median onset landing near 13-24 June is by
  construction, not evidence the event definition is right.
  Thresholds also retune every eval year, so the labelled event
  drifts slightly year to year (operationally honest, but the
  target is moving). Grid is coarse (5 mm steps, 35-205 mm used).
- **20 May onsets.** 70/1960 non-mountain district-years (3.6%)
  onset on 20 May because the trailing window includes 16-19 May
  rain; those years contribute no waiting instances, so the
  earliest onsets are never scored. Starting the season earlier
  would change the target; left as a known edge.
- **ERA5 is not ground truth.** HQ point, ~0.25 degree grid,
  69 unique cells for 77 districts, hill wet bias ~2x (Mustang
  ~8x, abstained). Hill/valley/inner-Terai ship with a bias flag,
  but their "onset" is an ERA5-defined event, not observed rain.
  No station-normal bias check per district was done for the 77.
- **Ship/abstain selection is post-hoc.** Low-skill abstention
  (Ilam, Panchthar; Tanahun ships after recalibration at
  +0.014/-0.009) uses full 2011-2025 skill, so for a
  2011 backtest date the selection itself peeked at the future.
  Belt-level gate is the primary decision; district skill from
  ~450 correlated instances is noisy.
- **Per-district models, no pooling.** Each district fits its own
  logistic on 20-34 correlated years. A pooled model with belt
  effects would likely be stabler; not tested.
- **Daily-instance weighting.** Late-onset years contribute more
  instances and dominate Brier. That matches daily operational
  scoring, but per-district-year equal weighting was not checked.
- **No live path.** No ingestion, ERA5 latency ignored, free-tier
  non-commercial licence, attribution required. Demo/backtest only.

## Numbers after fixes

- 77-district validation (56 non-mountain, n=24,966/horizon,
  after recalibration): pooled skill +0.078 (7d) / +0.052 (14d),
  AUC 0.799/0.823, ECE 0.026/0.042, year-cluster CI
  [0.060, 0.097] / [0.032, 0.072]. All belts positive:
  hill +0.075/+0.054, inner-terai +0.086/+0.052,
  terai +0.079/+0.047, valley +0.069/+0.067.
- Sample gate (8 HQ districts, logistic only, n=3,681):
  skill +0.086 [0.042, 0.137] / +0.076 [0.017, 0.136].
- Ship 54, abstain 23 (21 mountain + Ilam/Panchthar).
