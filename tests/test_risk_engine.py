"""5x5 risk scoring and the FAIR simulation."""
import unittest

from backend.fair_engine import run_fair_monte_carlo
from backend.risk import calculate_defensible_risk, risk_tier


class TestRiskScoring(unittest.TestCase):
    def test_passed_control_reduces_risk(self):
        self.assertEqual(calculate_defensible_risk(4, 5, "PASSED"), (20, 0.75, 2, 3, 6))

    def test_failed_control_gives_no_reduction(self):
        self.assertEqual(calculate_defensible_risk(5, 5, "FAILED"), (25, 0.0, 5, 5, 25))

    def test_halves_round_up_as_in_the_dashboard(self):
        self.assertEqual(calculate_defensible_risk(4, 5, "PASSED", "Transfer").residual_likelihood, 3)

    def test_avoid_removes_the_risk(self):
        self.assertEqual(calculate_defensible_risk(5, 5, "FAILED", "Avoid").residual_score, 1)

    def test_tier_boundaries(self):
        tiers = [risk_tier(score) for score in (1, 5, 6, 11, 12, 19, 20, 25)]
        self.assertEqual(tiers, ["Low", "Low", "Medium", "Medium", "High", "High", "Critical", "Critical"])


class TestFairSimulation(unittest.TestCase):
    def test_summary_is_consistent(self):
        result = run_fair_monte_carlo(iterations=1000)
        self.assertLessEqual(result["percentile_10"], result["median_50"])
        self.assertLessEqual(result["median_50"], result["percentile_90_var"])
        self.assertEqual(sum(b["count"] for b in result["histogram_bins"]), 1000)

    def test_same_inputs_give_the_same_result(self):
        self.assertEqual(run_fair_monte_carlo(iterations=200), run_fair_monte_carlo(iterations=200))

    def test_inputs_change_the_result(self):
        weak = run_fair_monte_carlo(iterations=500, control_strength=0.0)
        strong = run_fair_monte_carlo(iterations=500, control_strength=0.9)
        self.assertGreater(weak["mean_ale"], strong["mean_ale"])

    def test_perfect_controls_mean_no_loss(self):
        self.assertEqual(run_fair_monte_carlo(iterations=100, control_strength=1.0)["mean_ale"], 0)

    def test_invalid_inputs_are_rejected(self):
        for bad in ({"control_strength": 1.5}, {"tef_low": 50}, {"iterations": 0}):
            with self.subTest(bad), self.assertRaises(ValueError):
                run_fair_monte_carlo(**bad)


if __name__ == "__main__":
    unittest.main()
