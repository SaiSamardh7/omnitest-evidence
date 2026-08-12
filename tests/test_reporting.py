import unittest

from omnitest.models import BlindSpot, CheckResult, CheckSpec
from omnitest.reporting import calculate_risk


class ReportingTests(unittest.TestCase):
    def test_blind_spot_increases_risk_without_inflating_trust(self):
        plan = [CheckSpec("unit", "existing-tests", "unit", "x", [], "reason", 7)]
        results = [CheckResult("unit", "existing-tests", "passed", "ok", confidence=0.9)]
        baseline = calculate_risk(plan, results, [])
        with_gap = calculate_risk(plan, results, [BlindSpot("security", "missing", 10, "install")])
        self.assertGreater(with_gap.score, baseline.score)
        self.assertEqual(with_gap.trust_score, baseline.trust_score)


if __name__ == "__main__":
    unittest.main()

