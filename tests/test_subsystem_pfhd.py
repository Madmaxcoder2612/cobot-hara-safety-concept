"""Tests for the simplified PFHd model.

Run from the project folder:

    python -m unittest discover tests

The last test class compares the model with results from the free IFA tool
SISTEMA, once rows have been added to data/sistema_reference.csv.
"""

import contextlib
import csv
import io
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from subsystem_pfhd import (  # noqa: E402
    analyse,
    channel_mttfd,
    dc_average,
    dc_class,
    main,
    mttfd_class,
    pfhd,
    series_mttfd,
    symmetrise,
)

LAMBDA_100Y = 1 / (100 * 8760)


class CombinationRulesTest(unittest.TestCase):
    def test_series_mttfd(self):
        self.assertAlmostEqual(series_mttfd([100, 100]), 50)
        self.assertAlmostEqual(series_mttfd([30]), 30)
        self.assertAlmostEqual(series_mttfd([60, 30]), 20)

    def test_dc_average_is_weighted_by_failure_rate(self):
        self.assertAlmostEqual(dc_average([(100, 0.9), (100, 0.99)]), 0.945)
        # The part that fails more often (MTTFd 10) counts ten times as much.
        self.assertAlmostEqual(dc_average([(10, 0.6), (100, 0.99)]), 0.0699 / 0.11)

    def test_equal_channels_stay_equal(self):
        self.assertAlmostEqual(symmetrise(80, 80), 80)

    def test_unequal_channels(self):
        self.assertAlmostEqual(symmetrise(100, 50), 2 / 3 * (150 - 1 / (1 / 100 + 1 / 50)))
        self.assertTrue(50 < symmetrise(100, 50) < 100)

    def test_invalid_input_is_rejected(self):
        for bad in (lambda: series_mttfd([]), lambda: series_mttfd([0, 10]),
                    lambda: dc_average([]), lambda: dc_average([(10, 1.0)]),
                    lambda: symmetrise(0, 10)):
            with self.assertRaises(ValueError):
                bad()


class ClassesTest(unittest.TestCase):
    def test_mttfd_class_limits(self):
        cases = {3: "low", 9.99: "low", 10: "medium", 29.99: "medium", 30: "high", 100: "high", 500: "high"}
        for years, expected in cases.items():
            self.assertEqual(mttfd_class(years), expected, years)

    def test_mttfd_below_three_years_is_rejected(self):
        with self.assertRaises(ValueError):
            channel_mttfd(2.99)

    def test_mttfd_is_capped_at_100_years(self):
        self.assertEqual(channel_mttfd(150), 100)

    def test_dc_class_limits(self):
        cases = {0.0: "none", 0.59: "none", 0.6: "low", 0.89: "low", 0.9: "medium", 0.98: "medium", 0.99: "high"}
        for dc, expected in cases.items():
            self.assertEqual(dc_class(dc), expected, dc)


class SingleChannelTest(unittest.TestCase):
    def test_category_b_is_the_inverse_of_the_mttfd_in_hours(self):
        # 30 years: 1 / (30 * 8760) = 3.8e-6, the value usually quoted for it.
        self.assertAlmostEqual(pfhd("B", 30, 0.0), 3.805e-6, delta=0.01e-6)

    def test_category_b_and_1_ignore_diagnostics(self):
        self.assertEqual(pfhd("B", 50, 0.9), pfhd("B", 50, 0.0))
        self.assertEqual(pfhd("1", 50, 0.9), pfhd("B", 50, 0.0))

    def test_category_2_removes_the_detected_share(self):
        self.assertAlmostEqual(pfhd("2", 100, 0.9, ccf_score=70), 0.1 * LAMBDA_100Y)


class TwoChannelTest(unittest.TestCase):
    def test_hand_calculation(self):
        # beta * lambda + (1 - exp(-lambda_u * T))**2 / T, worked out by hand.
        lam, beta, hours = LAMBDA_100Y, 0.02, 20 * 8760
        lam_u = 0.98 * 0.1 * lam
        expected = beta * lam + (1 - math.exp(-lam_u * hours)) ** 2 / hours
        self.assertAlmostEqual(pfhd("3", 100, 0.9, ccf_score=70), expected, delta=expected * 1e-9)

    def test_matches_the_simple_form_when_failures_are_rare(self):
        # For small lambda_u * T the exponential form is the same as beta*lambda + lambda_u**2 * T.
        lam, beta, hours = LAMBDA_100Y, 0.02, 20 * 8760
        lam_u = 0.98 * 0.01 * lam
        simple = beta * lam + lam_u**2 * hours
        self.assertAlmostEqual(pfhd("3", 100, 0.99, ccf_score=70), simple, delta=simple * 0.01)

    def test_two_channels_beat_one(self):
        self.assertLess(pfhd("3", 30, 0.9, ccf_score=70), pfhd("B", 30, 0.0))
        self.assertLess(pfhd("3", 30, 0.9, ccf_score=70), pfhd("2", 30, 0.9, ccf_score=70))

    def test_better_diagnostics_lower_the_pfhd(self):
        values = [pfhd("3", 30, dc, ccf_score=70) for dc in (0.0, 0.6, 0.9, 0.99)]
        self.assertEqual(values, sorted(values, reverse=True))

    def test_longer_mttfd_lowers_the_pfhd(self):
        values = [pfhd("3", years, 0.9, ccf_score=70) for years in (3, 10, 30, 100)]
        self.assertEqual(values, sorted(values, reverse=True))

    def test_common_cause_sets_a_floor(self):
        # With perfect-ish diagnostics the result is dominated by beta * lambda.
        floor = 0.02 * LAMBDA_100Y
        self.assertGreater(pfhd("3", 100, 0.99, ccf_score=70), floor)
        self.assertLess(pfhd("3", 100, 0.99, ccf_score=70), 1.01 * floor)
        self.assertGreater(pfhd("3", 100, 0.99, ccf_score=70, beta=0.05),
                           pfhd("3", 100, 0.99, ccf_score=70, beta=0.02))

    def test_low_mttfd_and_no_diagnostics_stays_a_probability(self):
        # lambda_u * T is far above 1 here; the formula must not blow up.
        value = pfhd("3", 3, 0.0, ccf_score=70)
        self.assertLess(value, 1 / (20 * 8760) + 0.02 / (3 * 8760))


class RequirementsTest(unittest.TestCase):
    def test_ccf_score_below_65_is_rejected_for_categories_2_3_4(self):
        for category in ("2", "3", "4"):
            with self.assertRaises(ValueError):
                pfhd(category, 100, 0.9, ccf_score=64)

    def test_ccf_score_is_needed_for_categories_2_3_4(self):
        with self.assertRaises(ValueError):
            pfhd("3", 100, 0.9)

    def test_category_b_and_1_need_no_ccf_score(self):
        self.assertGreater(pfhd("B", 100, 0.0), 0)

    def test_bad_values_are_rejected(self):
        for bad in (lambda: pfhd("5", 100, 0.9), lambda: pfhd("3", 2, 0.9, 70),
                    lambda: pfhd("3", 100, 1.0, 70), lambda: pfhd("3", 100, -0.1, 70),
                    lambda: pfhd("3", 100, 0.9, 70, beta=1.0)):
            with self.assertRaises(ValueError):
                bad()


class AnalyseTest(unittest.TestCase):
    def test_components_feed_the_formula(self):
        channel = [(200, 0.9), (200, 0.9)]
        result = analyse("3", channel, ccf_score=70)
        self.assertAlmostEqual(result["mttfd"], 100)
        self.assertAlmostEqual(result["dc"], 0.9)
        self.assertAlmostEqual(result["pfhd"], pfhd("3", 100, 0.9, 70))
        self.assertEqual(result["mttfd_class"], "high")
        self.assertEqual(result["dc_class"], "medium")

    def test_unequal_channels_are_symmetrised(self):
        result = analyse("3", [(100, 0.9)], [(50, 0.9)], ccf_score=70)
        self.assertAlmostEqual(result["mttfd"], symmetrise(100, 50))

    def test_second_channel_is_ignored_for_single_channel_categories(self):
        a = analyse("2", [(100, 0.9)], [(10, 0.0)], ccf_score=70)
        b = analyse("2", [(100, 0.9)], ccf_score=70)
        self.assertEqual(a["pfhd"], b["pfhd"])


def run_quietly(args):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return main(args)


class CommandLineTest(unittest.TestCase):
    def test_normal_call_returns_zero(self):
        self.assertEqual(run_quietly(["--category", "3", "--mttfd", "100", "--dc", "0.9", "--ccf-score", "70"]), 0)

    def test_components_call_returns_zero(self):
        self.assertEqual(run_quietly(["--category", "3", "--components", "150:0.9,200:0.6", "--ccf-score", "70"]), 0)

    def test_requirement_failure_returns_two(self):
        self.assertEqual(run_quietly(["--category", "3", "--mttfd", "100", "--dc", "0.9", "--ccf-score", "50"]), 2)

    def test_missing_values_return_two(self):
        self.assertEqual(run_quietly(["--category", "3"]), 2)
        self.assertEqual(run_quietly(["--category", "3", "--components", "150"]), 2)

    def test_a_single_component_at_90_percent_is_medium(self):
        # Regression: 0.9 went through a weighted average and came back as 0.8999999.
        self.assertEqual(analyse("3", [(150, 0.9)], ccf_score=70)["dc_class"], "medium")


class SistemaReferenceTest(unittest.TestCase):
    """Compare with SISTEMA results. Skipped until rows are added to the CSV."""

    FACTOR = 2.0

    def test_model_is_within_a_factor_of_the_reference(self):
        with open(ROOT / "data" / "sistema_reference.csv", newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        if not rows:
            self.skipTest("no SISTEMA results in data/sistema_reference.csv yet")
        for row in rows:
            ccf = float(row["ccf_score"]) if row["ccf_score"] else None
            model = pfhd(row["category"], float(row["mttfd_years"]), float(row["dc"]), ccf)
            reference = float(row["sistema_pfhd"])
            ratio = model / reference
            self.assertTrue(1 / self.FACTOR <= ratio <= self.FACTOR,
                            f"{row}: model {model:.3g} vs SISTEMA {reference:.3g}")


if __name__ == "__main__":
    unittest.main()
