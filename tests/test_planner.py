from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from omnitest.discovery import inspect_repository
from omnitest.images import unpinned
from omnitest.planner import build_plan, identify_blind_spots


FIXTURES = Path(__file__).parent / "fixtures"


def _python_check(plan):
    return next(check for check in plan if check.id == "python-tests")


class PlannerTests(unittest.TestCase):
    def test_python_plan_contains_existing_and_specialist_checks(self):
        root = FIXTURES / "python_sample"
        inventory = inspect_repository(root)
        plan = build_plan(inventory, root)
        ids = {item.id for item in plan}
        self.assertIn("python-tests", ids)
        self.assertIn("semgrep", ids)
        self.assertIn("trivy", ids)

    def test_docker_isolation_does_not_invent_blind_spots_from_the_host_path(self):
        root = FIXTURES / "python_sample"
        inventory = inspect_repository(root)

        # A host with none of the specialist tools installed: under docker the
        # runtime images supply them, so neither availability nor the resulting
        # blind spots may be decided by the host PATH.
        with mock.patch("omnitest.planner.shutil.which", return_value=None):
            host = {c.id: c for c in build_plan(inventory, root, isolation="copy")}
            docker = {c.id: c for c in build_plan(inventory, root, isolation="docker")}

        self.assertFalse(host["semgrep"].enabled)
        self.assertFalse(host["trivy"].enabled)
        self.assertTrue(docker["semgrep"].enabled, "the runtime image supplies semgrep")
        self.assertTrue(docker["trivy"].enabled, "the runtime image supplies trivy")

        host_spots = {s.category for s in identify_blind_spots(inventory, list(host.values()))}
        docker_spots = {s.category for s in identify_blind_spots(inventory, list(docker.values()))}
        self.assertIn("security", host_spots)
        self.assertNotIn("security", docker_spots, "trivy runs in its image; this blind spot is invented")

    def test_python_check_prefers_the_project_virtualenv(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "repository"
            shutil.copytree(FIXTURES / "python_sample", root)
            plan = build_plan(inspect_repository(root), root)
            self.assertEqual(_python_check(plan).command[0], sys.executable)

            interpreter = root / ".venv" / "bin" / "python"
            interpreter.parent.mkdir(parents=True)
            interpreter.write_text("#!/bin/sh\n")
            plan = build_plan(inspect_repository(root), root)
            self.assertEqual(_python_check(plan).command[0], str(interpreter))

    def test_every_planned_runtime_image_is_pinned_by_digest(self):
        # A floating tag makes a run unreproducible and lets whoever controls the
        # tag choose what executes inside the sandbox.
        for fixture in ("python_sample", "node_sample"):
            root = FIXTURES / fixture
            plan = build_plan(inspect_repository(root), root)
            images = [check.runtime_image for check in plan if check.runtime_image]
            self.assertTrue(images, f"{fixture} planned no image to check")
            self.assertEqual(unpinned(images), [], f"{fixture} plans a floating tag")

    def test_web_app_exposes_accessibility_blind_spot(self):
        root = FIXTURES / "node_sample"
        inventory = inspect_repository(root)
        plan = build_plan(inventory, root)
        spots = identify_blind_spots(inventory, plan)
        self.assertIn("accessibility", {item.category for item in spots})


if __name__ == "__main__":
    unittest.main()

