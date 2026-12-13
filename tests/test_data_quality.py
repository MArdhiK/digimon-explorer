import csv
import tempfile
import unittest
from pathlib import Path

from scripts.data_quality import corrections, snapshot, compare, version_changes, commit_history


class QualityTests(unittest.TestCase):
    def test_corrections_preserve_source_and_reject_stale_rule(self):
        source = [dict(page_id=1, revision_id=5, fields={"next_forms": ["B[uncertain]"]})]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "corrections.csv"
            row = dict(correction_id="T1", status="approved", digimon_id="D1", expected_revision_id="5",
                       field="next_forms", action="exclude_value", old_value="B[uncertain]", new_value="",
                       reason="Source requires review", evidence_url="https://example.test/wiki/A?oldid=5")
            def save():
                with path.open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(row))
                    writer.writeheader()
                    writer.writerow(row)
            save()
            result, excluded, applied = corrections(source, path)
            self.assertEqual(source, result)
            self.assertIn(("D1", "next_forms", "B[uncertain]"), excluded)
            self.assertEqual(len(applied), 1)
            row["action"], row["new_value"] = "replace_value", "B"
            save()
            corrected, _, _ = corrections(source, path)
            self.assertEqual(corrected[0]["fields"]["next_forms"], ["B"])
            self.assertEqual(source[0]["fields"]["next_forms"], ["B[uncertain]"])
            row["expected_revision_id"] = "4"
            save()
            with self.assertRaisesRegex(ValueError, "Stale correction"):
                corrections(source, path)

    def test_version_changes_and_return_to_earlier_version(self):
        first = {"Digimon": ([], [dict(digimon_id="D1", name="A")])}
        second = {"Digimon": ([], [dict(digimon_id="D1", name="B"), dict(digimon_id="D2", name="C")])}
        self.assertEqual({r["change_type"] for r in compare(snapshot(first), snapshot(second))}, {"added", "changed"})
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            one, delta, previous = version_changes(output, first)
            self.assertTrue(delta["baseline"])
            commit_history(output, one, delta, previous)
            two, delta, previous = version_changes(output, second)
            self.assertEqual(delta["previous_version"], one["version_id"])
            commit_history(output, two, delta, previous)
            reverted, delta, previous = version_changes(output, first)
            self.assertEqual(delta["previous_version"], two["version_id"])
            self.assertEqual({r["change_type"] for r in delta["changes"]}, {"removed", "changed"})
            commit_history(output, reverted, delta, previous)
            _, repeated, _ = version_changes(output, first)
            self.assertEqual(delta, repeated)


if __name__ == "__main__":
    unittest.main()
