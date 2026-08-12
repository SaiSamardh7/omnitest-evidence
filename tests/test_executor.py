from pathlib import Path
import sys
import unittest

from omnitest.executor import execute_plan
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


if __name__ == "__main__":
    unittest.main()

