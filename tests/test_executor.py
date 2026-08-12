import os
from pathlib import Path
import sys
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

