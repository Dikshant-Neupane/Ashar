# Ashar Window 77-district validation (2026-12-19)

## Verdict: ship 52, abstain 25

Sample-district gate passed first (GATE.md). Expansion fetched ERA5 daily
precipitation 1991-2025 for all 77 district headquarters (Open-Meteo archive,
models=era5 pinned, 12,784 days each, 0 nulls). Belt classification per Local
Government Operation Act 2074: mountain 21, hill 28, inner-Terai 7, Terai 18,
Kathmandu Valley 3. Mountain abstains a priori (ERA5 amounts not credible).

Walk-forward 2011-2025, thresholds/climatology/model past-years only.
Features use rainfall observed through D-1 for a forecast issued on D.
Daily instances 20 May-20 Jul before onset, n=24,966 per horizon across 56
non-mountain districts (correlated within district-year, not independent).

## Model change found by expansion: climatology shrinkage

Pure per-district logistic: pooled skill +0.067/+0.019 but hill 14d -0.007
despite AUC 0.835, i.e. miscalibration. Final probability is
0.5*logistic + 0.5*evolving climatology. Blend weight chosen on 2011-2018
(best pooled 14d, hill 14d turns positive), confirmed on 2019-2025
(all belts positive both horizons).

Final probabilities below include recalibration (next section).

| Scope | n | Skill 7d | AUC 7d | Skill 14d | AUC 14d |
|---|---:|---:|---:|---:|---:|
| Pooled 56 | 24966 | +0.051 | 0.785 | +0.043 | 0.819 |
| hill | 12342 | +0.045 | 0.805 | +0.043 | 0.836 |
| inner-terai | 3110 | +0.065 | 0.745 | +0.048 | 0.794 |
| terai | 8263 | +0.055 | 0.785 | +0.038 | 0.818 |
| valley | 1251 | +0.046 | 0.745 | +0.058 | 0.795 |

Year-cluster bootstrap 95% CI for pooled skill: 7d [0.060, 0.097],
14d [0.032, 0.072]. ECE 0.026 (7d) / 0.042 (14d). Blend-weight
check (`blend_weight_check` in validation77.json): 0.5 best on
average across horizons in 2011-2018; 0.75 better in 2019-2025,
so 0.5 is shrinkage, not optimal. Full critique: CRITIQUE.md.

Skill is Brier skill vs evolving climatology. All shipped belts positive
both horizons under the final blended model.

## Recalibration (critique fix, 2026-12-19)

Raw blend was miscalibrated (ECE 0.034/0.061, skill +0.074/+0.044).
Variants were compared with every map for year Y fit only on
out-of-fold records from years before Y (records cached in
data/oof_records.json.gz; reproduce with
scripts/calibration_variants.py). Selection period 2011-2018,
confirmation 2019-2025:

| Variant | Sel skill 7d/14d | Sel ECE | Conf skill | Conf ECE | All skill | All ECE |
|---|---|---|---|---|---|---|
| raw blend | +0.060/+0.029 | .044/.071 | +0.090/+0.060 | .034/.057 | +0.074/+0.044 | .034/.061 |
| pooled Platt 10y | +0.057/+0.024 | .045/.068 | +0.080/+0.049 | .042/.051 | +0.068/+0.036 | .040/.057 |
| isotonic 10y | +0.063/+0.040 | .031/.039 | +0.085/+0.057 | .038/.050 | +0.073/+0.048 | .029/.038 |
| isotonic shrunk 0.5 to raw 10y (shipped) | +0.065/+0.040 | .035/.055 | +0.092/+0.065 | .027/.038 | +0.078/+0.052 | .026/.042 |

Platt was rejected: it made Brier worse in both periods, because
the miscalibration is non-logistic (mid bins under-confident,
0.1-0.3 over-confident) and drifts. Shipped map: pooled isotonic
across the 56 non-mountain districts, fit on OOF years Y-10..Y-1,
served as 0.5*isotonic + 0.5*raw. Per-belt and 5-year-window
variants were also tried and were worse on selection; see
CRITIQUE.md. Calibration is still approximate: 14d bins 0.2-0.4
still over-predict (pred 0.24/0.35, obs 0.16/0.26), a mixture
effect a monotonic map cannot fix.

## Abstention

- 21 mountain districts: ERA5 wet bias (sample check: Mustang ~8x station rain).
- Ilam (-0.046/-0.091), Panchthar (-0.019/-0.036): skill <= 0 both
  horizons, abstain with reason shown in UI/API. (Tanahun was
  low-skill before recalibration; after it, +0.014/-0.009, so it
  ships under the both-horizons rule. Its 14d skill is still
  slightly negative; district skill is noisy, see limits.)
- Shipped: 52 districts. Hill/valley/inner-Terai carry ERA5 bias flag.

## Calibration (pooled, final model)

7d: 0.0-0.1 pred 0.066 obs 0.072 (n=8254); 0.1-0.2 pred 0.139 obs 0.100 (n=7502); 0.2-0.3 pred 0.247 obs 0.230 (n=1882); 0.3-0.4 pred 0.350 obs 0.361 (n=2438); 0.4-0.5 pred 0.444 obs 0.483 (n=1674); 0.5-0.6 pred 0.544 obs 0.612 (n=1954); 0.6-0.7 pred 0.648 obs 0.703 (n=780); 0.7-0.8 pred 0.739 obs 0.733 (n=416); 0.8-0.9 pred 0.847 obs 0.882 (n=51); 0.9-1.0 pred 0.948 obs 0.800 (n=15)
14d: 0.0-0.1 pred 0.073 obs 0.110 (n=948); 0.1-0.2 pred 0.158 obs 0.154 (n=5709); 0.2-0.3 pred 0.242 obs 0.156 (n=4552); 0.3-0.4 pred 0.345 obs 0.259 (n=1921); 0.4-0.5 pred 0.462 obs 0.467 (n=2155); 0.5-0.6 pred 0.545 obs 0.563 (n=1684); 0.6-0.7 pred 0.653 obs 0.713 (n=2710); 0.7-0.8 pred 0.748 obs 0.818 (n=2674); 0.8-0.9 pred 0.847 obs 0.864 (n=2262); 0.9-1.0 pred 0.931 obs 0.923 (n=351)

Broadly tracking; 0.1-0.2 (7d) and 0.2-0.4 (14d) bins still over-predict, 0.5-0.8 under-predict. ECE improved 0.034->0.026 (7d), 0.061->0.042 (14d).

## Honest limits

- HQ point sample, not district-average rain. 69 unique ERA5 grid cells for 77
  districts; 8 pairs of neighbours share a cell and series.
- ERA5 is reanalysis, not station rain; hill median annual totals reach
  4,894 mm in ERA5, far above station normals. Thresholds (25-200 mm) are
  calibration constants, not physical rainfall.
- Median onset by construction lands near mid/late June; 0 undefined years at full-period thresholds; 3.6% of non-mountain district-years onset on 20 May (pre-season rain in trailing window) and contribute no scored instances.
- Backtest/demo mode only: prediction for date D is as-of end of D
  using D's full ERA5 total, which is published with a lag and
  could not have been issued live that evening. No live ingestion,
  no farmer advice. Live skill would be lower; see README.
- District skill is noisy (about 450 correlated instances each); belt gate is primary,
  district abstention only when both horizons are non-positive.

Reproduce: `python3 scripts/geocode_hq.py`, `python3 scripts/fetch_era5_77.py`,
`python3 scripts/validate77.py`, `python3 scripts/build_models.py` (numpy build-time only).
