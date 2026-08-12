from pathlib import Path
import shutil
import tempfile
import unittest

from omnitest.discovery import inspect_repository, scan_files
from omnitest.generation import propose_test_candidates


FIXTURES = Path(__file__).parent / "fixtures"


class DiscoveryTests(unittest.TestCase):
    def test_detects_python_and_tests(self):
        inventory = inspect_repository(FIXTURES / "python_sample")
        self.assertIn("Python", inventory.languages)
        self.assertIn("pytest", inventory.frameworks)
        self.assertEqual(len(inventory.test_files), 1)

    def test_scans_a_repository_stored_under_an_ignored_directory_name(self):
        """SKIP_DIRS must apply below the root, not to the absolute path."""
        with tempfile.TemporaryDirectory() as temp:
            for ignored in ("build", "dist", "target", "node_modules"):
                root = Path(temp) / ignored / "repository"
                shutil.copytree(FIXTURES / "python_sample", root)
                inventory = inspect_repository(root)
                self.assertIn("Python", inventory.languages, f"blind under {ignored}/")
                self.assertEqual(len(inventory.test_files), 1, f"blind under {ignored}/")

    def test_compiled_artifacts_are_not_counted_as_tests(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "repository"
            shutil.copytree(FIXTURES / "python_sample", root)
            cache = root / "tests" / "__pycache__"
            cache.mkdir(parents=True)
            (cache / "test_auth_service.cpython-312.pyc").write_bytes(b"\x00compiled")
            (root / "tests" / "fixture_data.json").write_text("{}")
            inventory = inspect_repository(root)
            self.assertEqual(inventory.test_files, ["tests/test_auth_service.py"])

    def test_scan_prunes_ignored_directories_instead_of_descending(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "repository"
            (root / "src").mkdir(parents=True)
            (root / "src" / "app.py").write_text("x = 1\n")
            buried = root / "node_modules" / "pkg" / "deep" / "deeper"
            buried.mkdir(parents=True)
            for index in range(25):
                (buried / f"m{index}.js").write_text("1\n")
            files, truncated = scan_files(root)
            self.assertEqual([p.name for p in files], ["app.py"])
            self.assertFalse(truncated)

    def test_scan_reports_truncation_at_the_file_limit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "repository"
            root.mkdir(parents=True)
            for index in range(10):
                (root / f"f{index}.py").write_text("1\n")
            files, truncated = scan_files(root, max_files=4)
            self.assertEqual(len(files), 4)
            self.assertTrue(truncated)

    def test_shared_walk_matches_an_independent_walk(self):
        root = FIXTURES / "node_sample"
        files, _ = scan_files(root.resolve())
        self.assertEqual(inspect_repository(root, files=files), inspect_repository(root))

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

