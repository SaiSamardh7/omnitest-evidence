import os
from pathlib import Path
import sys
import tempfile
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

    def test_stale_artifacts_from_an_earlier_run_are_not_reported_as_fresh(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "repository"
            artifacts = root / ".omnitest" / "artifacts"
            artifacts.mkdir(parents=True)
            stale = artifacts / "pytest.xml"
            stale.write_text('<testsuite tests="9" failures="0"/>', encoding="utf-8")
            old = time.time() - 3600
            os.utime(stale, (old, old))

            check = CheckSpec(
                "python-tests", "existing-tests", "Python", "pytest",
                [sys.executable, "-c", "pass"], "test", 7,
                artifact_globs=[".omnitest/artifacts/pytest.xml"],
            )
            result = execute_plan(root, [check], allow_execution=True, isolation="in-place")[0]
            self.assertEqual(result.artifacts, [])
            self.assertNotIn("9 tests", " ".join(result.evidence))

    def test_exit_zero_without_the_promised_artifact_is_not_reported_as_passed(self):
        # The failure this guards: a runner whose reporter flag silently stopped
        # working, or a suite that exited 0 after collecting nothing.
        check = CheckSpec(
            "python-tests", "existing-tests", "Python", "pytest",
            [sys.executable, "-c", "pass"], "test", 7,
            artifact_globs=[".omnitest/artifacts/pytest.xml"],
        )
        result = execute_plan(FIXTURE, [check], allow_execution=True, isolation="copy")[0]
        self.assertEqual(result.status, "passed-unverified")
        self.assertEqual(result.exit_code, 0)
        self.assertLess(result.confidence, 0.5)
        self.assertIn("unverified", result.summary)

    def test_a_check_promising_no_artifact_still_passes_on_its_exit_code(self):
        # `go test ./...` and `npm test` produce no report by default; the exit
        # code is the evidence and must not be downgraded.
        check = CheckSpec(
            "node-tests", "existing-tests", "Node", "custom",
            [sys.executable, "-c", "pass"], "test", 7,
        )
        result = execute_plan(FIXTURE, [check], allow_execution=True, isolation="copy")[0]
        self.assertEqual(result.status, "passed")

    def test_copy_isolation_gives_the_workspace_its_dependencies(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "repository"
            (root / "node_modules" / ".bin").mkdir(parents=True)
            (root / "node_modules" / ".bin" / "marker").write_text("installed\n")
            (root / "packages" / "api" / "node_modules").mkdir(parents=True)

            check = CheckSpec(
                "deps", "existing-tests", "Deps", "custom",
                [sys.executable, "-c",
                 "import pathlib;print(pathlib.Path('node_modules/.bin/marker').read_text().strip());"
                 "print(pathlib.Path('packages/api/node_modules').is_dir())"],
                "test", 1,
            )
            result = execute_plan(root, [check], allow_execution=True, isolation="copy")[0]
            self.assertEqual(result.status, "passed", result.stderr_tail)
            self.assertIn("installed", result.stdout_tail)
            self.assertIn("True", result.stdout_tail, "nested node_modules was not linked")

    def test_docker_prefers_the_portable_container_command(self):
        check = CheckSpec(
            "python-tests", "existing-tests", "Python", "pytest",
            ["/opt/some-host-only/bin/python3", "-m", "pytest"], "test", 7,
            runtime_image="python:3.12-slim", container_command=["python", "-m", "pytest"],
        )
        rendered = " ".join(_docker_command(FIXTURE, check, "none", FIXTURE))
        self.assertIn("python -m pytest", rendered)
        self.assertNotIn("/opt/some-host-only/bin/python3", rendered)

    def test_docker_working_directory_and_command_survive_shell_metacharacters(self):
        check = CheckSpec(
            "hostile", "existing-tests", "Hostile", "custom",
            ["./run tests", "--name", "a'b; rm -rf /"], "test", 7,
            runtime_image="python:3.12-slim", working_directory="services/my app",
        )
        rendered = " ".join(_docker_command(FIXTURE, check, "none", FIXTURE))
        self.assertIn("cd '/work/services/my app'", rendered)
        self.assertIn("'./run tests'", rendered)
        self.assertNotIn("; rm -rf / ", rendered, "argument escaped its quoting")


if __name__ == "__main__":
    unittest.main()

