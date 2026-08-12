import os
from pathlib import Path
import sys
import time
import unittest
from unittest import mock

from omnitest.executor import _docker_command, execute_plan
from omnitest.models import CheckSpec


FIXTURE = Path(__file__).parent / "fixtures" / "python_sample"


class ExecutorTests(unittest.TestCase):
    def test_requires_explicit_execution(self):
        check = CheckSpec("safe", "existing-tests", "Safe", "custom", [sys.executable, "-c", "print('ok')"], "test", 1)
        result = execute_plan(FIXTURE, [check], allow_execution=False)[0]
        self.assertEqual(result.status, "not-run")

    def test_executes_in_copy_and_records_process_evidence(self):
        check = CheckSpec("safe", "existing-tests", "Safe", "custom", [sys.executable, "-c", "print('ok')"], "test", 1)
        result = execute_plan(FIXTURE, [check], allow_execution=True, isolation="copy")[0]
        self.assertEqual(result.status, "passed")
        self.assertEqual(result.exit_code, 0)
        self.assertIn("Process exit code: 0", result.evidence)
        self.assertIn("ok", result.stdout_tail)

    def test_host_secrets_are_not_forwarded_to_executed_code(self):
        check = CheckSpec(
            "leak", "existing-tests", "Leak", "custom",
            [sys.executable, "-c", "import os;print(os.environ.get('OMNITEST_FAKE_TOKEN', 'absent'))"],
            "test", 1,
        )
        with mock.patch.dict(os.environ, {"OMNITEST_FAKE_TOKEN": "sk-live-secret"}):
            result = execute_plan(FIXTURE, [check], allow_execution=True, isolation="copy")[0]
            self.assertIn("absent", result.stdout_tail)
            self.assertNotIn("sk-live-secret", result.stdout_tail)

            inherited = execute_plan(
                FIXTURE, [check], allow_execution=True, isolation="copy", inherit_environment=True,
            )[0]
            self.assertIn("sk-live-secret", inherited.stdout_tail)

    def test_results_keep_plan_order_when_checks_run_concurrently(self):
        def sleeper(name: str, seconds: str) -> CheckSpec:
            return CheckSpec(
                name, "existing-tests", name, "custom",
                [sys.executable, "-c", f"import time;time.sleep({seconds});print('{name}')"],
                "test", 1,
            )

        # Deliberately reversed durations: a naive completion-order collector
        # would return these backwards.
        plan = [sleeper("slow", "0.30"), sleeper("medium", "0.15"), sleeper("fast", "0.01")]
        started = time.monotonic()
        results = execute_plan(FIXTURE, plan, allow_execution=True, isolation="copy", jobs=3)
        elapsed = time.monotonic() - started

        self.assertEqual([r.check_id for r in results], ["slow", "medium", "fast"])
        self.assertTrue(all(r.status == "passed" for r in results))
        self.assertLess(elapsed, 0.46, "checks did not overlap")

    def test_in_place_isolation_never_runs_checks_concurrently(self):
        plan = [
            CheckSpec(
                f"check-{index}", "existing-tests", "Serial", "custom",
                [sys.executable, "-c", "import time;time.sleep(0.05)"], "test", 1,
            )
            for index in range(3)
        ]
        with mock.patch("omnitest.executor.ThreadPoolExecutor") as pool:
            results = execute_plan(FIXTURE, plan, allow_execution=True, isolation="in-place", jobs=8)
        pool.assert_not_called()
        self.assertEqual([r.check_id for r in results], ["check-0", "check-1", "check-2"])

    def test_disabled_checks_keep_their_position_in_the_results(self):
        plan = [
            CheckSpec("first", "existing-tests", "First", "custom", [sys.executable, "-c", "pass"], "test", 1),
            CheckSpec(
                "missing", "static", "Missing", "custom", ["definitely-not-installed"], "test", 1,
                enabled=False, disabled_reason="Required executable(s) not installed: definitely-not-installed",
            ),
            CheckSpec("last", "existing-tests", "Last", "custom", [sys.executable, "-c", "pass"], "test", 1),
        ]
        results = execute_plan(FIXTURE, plan, allow_execution=True, isolation="copy", jobs=4)
        self.assertEqual([r.check_id for r in results], ["first", "missing", "last"])
        self.assertEqual([r.status for r in results], ["passed", "unavailable", "passed"])

    def test_docker_prefers_the_portable_container_command(self):
        check = CheckSpec(
            "python-tests", "existing-tests", "Python", "pytest",
            ["/opt/some-host-only/bin/python3", "-m", "pytest"], "test", 7,
            runtime_image="python:3.12-slim", container_command=["python", "-m", "pytest"],
        )
        rendered = " ".join(_docker_command(FIXTURE, check, "none", FIXTURE))
        self.assertIn("'python' '-m' 'pytest'", rendered)
        self.assertNotIn("/opt/some-host-only/bin/python3", rendered)


if __name__ == "__main__":
    unittest.main()

