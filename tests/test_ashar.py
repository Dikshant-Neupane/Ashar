import json
import os
import random
import sys
import unittest
from unittest.mock import patch
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from app import district_list, predict  # noqa: E402
from ashar import (  # noqa: E402
    DEFAULT_DATA,
    DISTRICTS,
    Logistic,
    calibrate,
    evolving_climatology,
    fit_isotonic,
    instances,
    load_series,
    onset_day,
    season_index,
    trailing,
)
from live_data import fetch_daily_weather  # noqa: E402

SERIES = load_series(DEFAULT_DATA)
ROOT = os.path.join(os.path.dirname(__file__), "..")


class TestCoverage(unittest.TestCase):
    def test_77_districts_52_shipped_25_abstain(self):
        self.assertEqual(len(DISTRICTS), 77)
        rows = district_list()
        self.assertEqual(sum(1 for r in rows if r["ship"]), 52)
        self.assertEqual(sum(1 for r in rows if not r["ship"]), 25)

    def test_belt_counts(self):
        from collections import Counter

        self.assertEqual(
            Counter(m["belt"] for m in DISTRICTS.values()),
            {"mountain": 21, "hill": 28, "inner-terai": 7, "terai": 18, "valley": 3},
        )

    def test_series_complete(self):
        self.assertEqual(len(SERIES), 77)
        for name, s in SERIES.items():
            self.assertEqual(len(s), 12784, name)


class TestTarget(unittest.TestCase):
    def test_onset_is_observable_trailing_crossing(self):
        s = SERIES["Bhaktapur"]
        onset = onset_day(s, 2024, 100)
        self.assertGreaterEqual(trailing(s, onset, 5), 100)
        self.assertLess(trailing(s, onset - timedelta(days=1), 5), 100)

    def test_abstain_mountain_and_low_skill(self):
        for name in ("Mustang", "Mustang (Jomsom)", "Jumla", "Ilam", "Panchthar"):
            self.assertEqual(predict(name, date(2025, 6, 10))["state"], "abstain", name)

    def test_unknown_and_alias(self):
        self.assertIsNone(predict("Nowhere", date(2025, 6, 10)))
        self.assertEqual(predict("bhaktapur", date(2025, 6, 10))["district"], "Bhaktapur")
        self.assertEqual(predict("Pokhara", date(2025, 6, 10))["district"], "Kaski")

    def test_pre_season_stale_post_onset(self):
        self.assertEqual(predict("Bhaktapur", date(2025, 1, 15))["state"], "pre-season")
        self.assertEqual(predict("Bhaktapur", date(2030, 6, 10))["state"], "abstain")
        self.assertEqual(predict("Bhaktapur", date(2025, 8, 1))["state"], "onset-already")

    def test_unseen_random_all_shipped_probabilities_valid(self):
        rng = random.Random(20261219)
        shipped = [r["name"] for r in district_list() if r["ship"]]
        checked = 0
        for _ in range(300):
            name = rng.choice(shipped)
            day = date(rng.randint(2015, 2025), rng.randint(5, 7), rng.randint(1, 28))
            if day < date(day.year, 5, 20) or day > date(day.year, 7, 20):
                continue
            r = predict(name, day)
            if r["state"] == "waiting":
                checked += 1
                self.assertTrue(0 <= r["p_onset_7d"] <= r["p_onset_14d"] <= 1, r)
                self.assertTrue(0 <= r["climatology_7d"] <= 1, r)
        self.assertGreater(checked, 50)

    def test_validation_file_belts_positive(self):
        v = json.load(open(os.path.join(ROOT, "data", "validation77.json")))
        for belt, horizons in v["by_belt"].items():
            for h in ("7", "14"):
                self.assertGreater(horizons[h]["skill"], 0, (belt, h))
        self.assertGreater(v["pooled"]["7"]["skill"], 0)
        self.assertGreater(v["pooled"]["14"]["skill"], 0)


class TestCritiqueFixes(unittest.TestCase):
    """Regression tests for the 2026-12-19 critique (CRITIQUE.md)."""

    def test_serving_model_is_past_only(self):
        r = predict("Bhaktapur", date(2015, 6, 10))
        self.assertEqual(r["trained_years"], "1991-2014")
        r25 = predict("Bhaktapur", date(2025, 6, 10))
        self.assertEqual(r25["trained_years"], "1991-2024")
        self.assertNotEqual(r["climatology_7d"], r25["climatology_7d"])

    def test_out_of_archive_abstains_not_crashes(self):
        self.assertEqual(predict("Bhaktapur", date(1980, 6, 10))["state"], "abstain")
        self.assertEqual(predict("Bhaktapur", date(2005, 6, 10))["state"], "abstain")

    def test_undefined_onset_year_kept_as_negatives(self):
        dry = {date(2020, 1, 1) + timedelta(days=i): 0.0 for i in range(366)}
        rows = instances(dry, [2020], threshold=50, horizon=7)
        self.assertEqual(len(rows), 62)
        self.assertTrue(all(label == 0 for _, label, _ in rows))

    def test_climatology_counts_undefined_years(self):
        p = evolving_climatology([date(2010, 6, 15), None], date(2020, 6, 10), 7)
        self.assertAlmostEqual(p, 1.1 / 3)

    def test_season_index_leap_safe(self):
        self.assertEqual(season_index(date(2024, 6, 13)), season_index(date(2025, 6, 13)))

    def test_isotonic_fixes_compressed_probabilities(self):
        rng = random.Random(7)
        pairs = []
        for _ in range(8000):
            true = rng.random()
            pairs.append((0.5 * true + 0.25, 1 if rng.random() < true else 0))
        bp = fit_isotonic(pairs)
        values = [v for _, v in bp]
        self.assertEqual(values, sorted(values))  # monotonic
        from ashar import brier

        self.assertLess(brier([(calibrate(p, bp), y) for p, y in pairs]), brier(pairs))

    def test_calibration_improved_ece_and_skill(self):
        v = json.load(open(os.path.join(ROOT, "data", "validation77.json")))
        for h in ("7", "14"):
            self.assertLess(v["ece"][h], v["ece_uncalibrated"][h], h)
            self.assertGreaterEqual(
                v["pooled"][h]["skill"], v["pooled_uncalibrated"][h]["skill"], h
            )
            for year, horizons in v["calibration_by_year"].items():
                values = [val for _, val in horizons[h]]
                self.assertEqual(values, sorted(values), (year, h))

    def test_live_semantics_stated(self):
        r = predict("Bhaktapur", date(2025, 6, 10))
        self.assertEqual(r["mode"], "lag-aligned-backtest")
        self.assertEqual(r["data_through"], "2025-06-09")
        self.assertFalse(r["available_live_same_evening"])

    def test_logistic_converges(self):
        X = [[float(i % 7), float(i % 3)] for i in range(200)]
        y = [1 if r[0] + r[1] > 5 else 0 for r in X]
        self.assertTrue(Logistic().fit(X, y).converged)

    def test_live_weather_source_has_d_minus_one_cutoff(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return (b'{"daily":{"time":["2026-06-09","2026-06-10",'
                        b'"2026-06-11"],"precipitation_sum":[1,2,3],'
                        b'"precipitation_probability_max":[10,20,30]}}')

        with patch("live_data.urlopen", return_value=Response()):
            result = fetch_daily_weather(27.67, 85.43, date(2026, 6, 10))
        self.assertEqual(result["observed_through"], "2026-06-09")
        self.assertTrue(result["daily"][1]["is_observed_cutoff"] is False)

    def test_live_gate_failed_and_not_promoted(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        with open(os.path.join(root, "data", "live_validation.json")) as f:
            validation = json.load(f)
        with open(os.path.join(root, "data", "live_correction.json")) as f:
            correction = json.load(f)
        self.assertFalse(validation["gate"]["passed"])
        self.assertFalse(correction["gate_passed"])
        self.assertEqual(len(correction["factors"]), 52)
        with open(os.path.join(root, "web", "index.html")) as f:
            html = f.read()
        self.assertNotIn("/api/live-predict", html)
        self.assertIn("52 of 77", html)


if __name__ == "__main__":
    unittest.main()
