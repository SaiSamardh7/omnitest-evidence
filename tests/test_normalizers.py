from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from omnitest.normalizers import normalize_artifacts


class NormalizerTests(unittest.TestCase):
    def test_junit_failure_becomes_finding(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "junit.xml"
            path.write_text(
                '<testsuite tests="1" failures="1"><testcase name="bad" file="x.py" line="7"><failure message="boom"/></testcase></testsuite>',
                encoding="utf-8",
            )
            findings, evidence, _ = normalize_artifacts([path])
            self.assertEqual(findings[0].message, "boom")
            self.assertIn("1 failures", evidence[0])

    def test_sarif_location_is_preserved(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "scan.sarif"
            path.write_text(
                '{"runs":[{"results":[{"ruleId":"SEC-1","level":"error","message":{"text":"bad"},"locations":[{"physicalLocation":{"artifactLocation":{"uri":"a.py"},"region":{"startLine":4}}}]}]}]}',
                encoding="utf-8",
            )
            findings, _, _ = normalize_artifacts([path])
            self.assertEqual((findings[0].rule_id, findings[0].path, findings[0].line), ("SEC-1", "a.py", 4))


if __name__ == "__main__":
    unittest.main()

