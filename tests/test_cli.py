import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from omnitest.cli import main


FIXTURE = Path(__file__).parent / "fixtures" / "python_sample"


class CliTests(unittest.TestCase):
    def test_nonexecuting_scan_writes_machine_and_human_reports(self):
        with TemporaryDirectory() as temp:
            json_path = Path(temp) / "report.json"
            md_path = Path(temp) / "report.md"
            code = main(["scan", str(FIXTURE), "--core-only", "--output", str(json_path), "--markdown", str(md_path)])
            self.assertEqual(code, 0)
            report = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(report["schema_version"], "1.0")
            self.assertEqual(report["results"][0]["status"], "not-run")
            self.assertIn("What was never tested", md_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
