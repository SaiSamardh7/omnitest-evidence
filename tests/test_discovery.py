from pathlib import Path
import unittest

from omnitest.discovery import inspect_repository
from omnitest.generation import propose_test_candidates


FIXTURES = Path(__file__).parent / "fixtures"


class DiscoveryTests(unittest.TestCase):
    def test_detects_python_and_tests(self):
        inventory = inspect_repository(FIXTURES / "python_sample")
        self.assertIn("Python", inventory.languages)
        self.assertIn("pytest", inventory.frameworks)
        self.assertEqual(len(inventory.test_files), 1)

    def test_detects_node_frameworks(self):
        inventory = inspect_repository(FIXTURES / "node_sample")
        self.assertIn("TypeScript", inventory.languages)
        self.assertIn("React", inventory.frameworks)
        self.assertIn("Playwright", inventory.frameworks)

    def test_generation_candidates_require_observable_gap(self):
        root = FIXTURES / "node_sample"
        inventory = inspect_repository(root)
        candidates = propose_test_candidates(root, inventory)
        self.assertEqual(candidates[0].source, "src/payment.ts")
        self.assertEqual(candidates[0].priority, "high")
        self.assertGreaterEqual(candidates[0].confidence, 0.8)


if __name__ == "__main__":
    unittest.main()

