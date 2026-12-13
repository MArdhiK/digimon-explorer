import csv
import json
import tempfile
import unittest
import subprocess
from pathlib import Path
from unittest.mock import patch
from refresh_dataset import validate_report_data, run


class RefreshValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.current = Path(self.temp.name) / "current"
        self.candidate = Path(self.temp.name) / "candidate"
        self.current.mkdir()
        self.candidate.mkdir()
        for folder in (self.current, self.candidate):
            self.write(folder, ["Digimon ID", "Portrait"], [["D1", "image"]])

    def write(self, folder, columns, values):
        with (folder / "Profiles.csv").open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.writer(stream)
            writer.writerow(columns)
            writer.writerows(values)

    def test_accepts_new_species_with_existing_schema(self):
        self.write(self.candidate, ["Digimon ID", "Portrait"], [["D1", "image"], ["D2", "new"]])
        validate_report_data(self.candidate, self.current)

    def test_rejects_incompatible_columns(self):
        self.write(self.candidate, ["Name", "Portrait"], [["Agumon", "image"]])
        with self.assertRaisesRegex(ValueError, "columns changed"):
            validate_report_data(self.candidate, self.current)

    def test_rejects_missing_table(self):
        (self.candidate / "Profiles.csv").unlink()
        with self.assertRaisesRegex(ValueError, "table set changed"):
            validate_report_data(self.candidate, self.current)

    def test_ignores_retired_csv_not_used_by_model(self):
        model = self.current.parent / "Digimon.SemanticModel/model.bim"
        model.parent.mkdir()
        model.write_text(json.dumps({"model": {"tables": [{"name": "Profiles"}]}}))
        (self.current / "Retired.csv").write_text("old\n")
        validate_report_data(self.candidate, self.current)

    def test_rejects_duplicate_ids(self):
        self.write(self.candidate, ["Digimon ID", "Portrait"], [["D1", "a"], ["D1", "b"]])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate_report_data(self.candidate, self.current)

    def test_failed_scrape_preserves_published_data(self):
        root = Path(self.temp.name)
        (root / "data_corrections.csv").write_text("header\n")
        (root / "refresh_dataset.py").write_text("# fixture runner\n")
        (root / "scripts").mkdir()
        published = root / "powerbi_data"
        published.mkdir()
        sentinel = published / "Digimon.csv"
        sentinel.write_text("existing dataset\n")
        with patch("refresh_dataset.restore"), patch("refresh_dataset.subprocess.run", side_effect=subprocess.CalledProcessError(1, "scraper")):
            with self.assertRaises(subprocess.CalledProcessError):
                run(root, publish=True)
        self.assertEqual(sentinel.read_text(), "existing dataset\n")


if __name__ == "__main__":
    unittest.main()
