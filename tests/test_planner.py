from pathlib import Path
import unittest

from omnitest.discovery import inspect_repository
from omnitest.planner import build_plan, identify_blind_spots


FIXTURES = Path(__file__).parent / "fixtures"


class PlannerTests(unittest.TestCase):
    def test_python_plan_contains_existing_and_specialist_checks(self):
        root = FIXTURES / "python_sample"
        inventory = inspect_repository(root)
        plan = build_plan(inventory, root)
        ids = {item.id for item in plan}
        self.assertIn("python-tests", ids)
        self.assertIn("semgrep", ids)
        self.assertIn("trivy", ids)

    def test_web_app_exposes_accessibility_blind_spot(self):
        root = FIXTURES / "node_sample"
        inventory = inspect_repository(root)
        plan = build_plan(inventory, root)
        spots = identify_blind_spots(inventory, plan)
        self.assertIn("accessibility", {item.category for item in spots})


if __name__ == "__main__":
    unittest.main()

