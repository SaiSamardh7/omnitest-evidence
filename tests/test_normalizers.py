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

    def test_unrelated_json_is_not_reported_as_a_clean_scan(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "package.json"
            path.write_text('{"name": "app", "version": "1.0.0"}', encoding="utf-8")
            findings, evidence, _ = normalize_artifacts([path])
            self.assertEqual(findings, [])
            self.assertIn("Ignored non-SARIF", evidence[0])
            self.assertNotIn("0 finding(s)", " ".join(evidence))

    def test_suite_that_executed_nothing_is_not_passing_evidence(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "junit.xml"
            path.write_text('<testsuite tests="0" failures="0" errors="0"/>', encoding="utf-8")
            findings, _, _ = normalize_artifacts([path])
            self.assertEqual([f.rule_id for f in findings], ["no-tests-executed"])
            self.assertEqual(findings[0].severity, "error")

    def test_unrecognised_xml_is_ignored_rather_than_counted(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "config.xml"
            path.write_text("<settings><option name='a'/></settings>", encoding="utf-8")
            findings, evidence, _ = normalize_artifacts([path])
            self.assertEqual(findings, [])
            self.assertIn("Ignored unrecognised", evidence[0])


if __name__ == "__main__":
    unittest.main()

