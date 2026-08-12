import unittest

from omnitest.catalog import integration_status


class CatalogTests(unittest.TestCase):
    def test_catalog_exposes_every_documented_specialist(self):
        rows = integration_status()
        names = {row["name"] for row in rows}
        self.assertTrue({"Agentic QE", "SPECTRA", "MegaLinter", "TestSpark", "EvoMaster", "Schemathesis", "Playwright", "Testcontainers", "Trivy", "Semgrep"}.issubset(names))
        self.assertTrue(all("limitation" in row for row in rows))


if __name__ == "__main__":
    unittest.main()
