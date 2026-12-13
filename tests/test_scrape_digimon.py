"""Offline regression checks for data relationships that are easy to misparse."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

from scripts.scrape_digimon import apply_trailmon_description, export_results, parse_species


# Deliberately mix bare lead text, citations, collapsed fields, nested attacks,
# fusion formulas, and language labels: all occur in the inspected wiki pages.
HTML = '''<div class="mw-parser-output">
<aside class="portable-infobox">
<h2>Example</h2>
<figure class="pi-image"><a href="https://static.wikia.nocookie.net/example.png"><img src="thumb.png"></a></figure>
<div class="pi-data"><h3 class="pi-data-label">Attribute</h3><div class="pi-data-value">Vaccine<br>None<br>Unidentified</div></div>
<div class="pi-data"><h3 class="pi-data-label">Type</h3><div class="pi-data-value">(Ja/En:) Holy Warrior<br>(En:) Warrior</div></div>
<div class="pi-data"><h3 class="pi-data-label">Prior forms</h3><div class="pi-data-value">WarGreymon + MetalGarurumon<br>Agumon + Gabumon</div></div>
<div class="pi-data"><h3 class="pi-data-label">Next forms</h3><div class="pi-data-value">Mastemon<br>* (w/ LadyDevimon)<br>Another</div></div>
<div class="pi-data"><h3 class="pi-data-label">Debut</h3><div class="pi-data-value">EXCLUDED</div></div>
<div class="pi-data"><h3 class="pi-data-label">Partners</h3><div class="pi-data-value">EXCLUDED</div></div>
<table><caption>Variations</caption><tr><td class="pi-data-value">• Variant A<br>• Variant B</td></tr></table>
<table><caption>Other Names</caption><tr><td class="pi-data-value">• (En:) Example Classic<br>• (Ko:) Example</td></tr></table>
<table><caption>New Field</caption><tr><td class="pi-data-value">One<br>Two</td></tr></table>
</aside><div class="dablink">EXCLUDED notice</div>
<b>Example</b> is a Digimon with <a>armor</a>.<sup class="reference">[1]</sup>
<p>It has another opening paragraph.</p>
<p><b>Attacks</b></p>
<ul><li><b>Fire</b> (<i>Flame</i>): Burns foes.<ul><li><b>Air Fire</b></li></ul></li>
<li><b>Ice</b>: Freezes foes: completely.</li></ul>
<h2>Fiction</h2><p>EXCLUDED fiction</p><ul><li><b>Wrong Attack</b>: No.</li></ul>
</div>'''


class ExtractionTests(unittest.TestCase):
    def test_trailmon_override_uses_explicit_members_and_preserves_original(self):
        parent = {"text": {"*": '<div class="mw-parser-output"><p>General Trailmon description.</p>'
                  '<p>Attacks</p><ul><li>Attack text.</li></ul><h2>Trailmon species</h2>'
                  '<div><a href="/wiki/Trailmon_(Angler)">Angler</a>'
                  '<a href="/wiki/Battle_Armament_Trailmon">Battle Armament Trailmon</a></div>'
                  '<h2>Notes and references</h2></div>'}}
        member = {"name": "Trailmon (Angler)", "description": "Original lead.", "main_image_path": "angler.jpg"}
        self.assertTrue(apply_trailmon_description(member, parent))
        self.assertEqual(member["description"], "General Trailmon description.")
        self.assertEqual(member["original_description"], "Original lead.")
        self.assertEqual(member["main_image_path"], "angler.jpg")
        apply_trailmon_description(member, parent)
        self.assertEqual(member["original_description"], "Original lead.")
        unrelated = {"name": "Unlisted Trailmon", "description": "Keep this."}
        self.assertFalse(apply_trailmon_description(unrelated, parent))
        self.assertEqual(unrelated["description"], "Keep this.")

    def setUp(self):
        self.record = parse_species(HTML, "Example", 123)

    def test_lead_includes_bare_text_but_excludes_notices_and_fiction(self):
        description = self.record["description"]
        self.assertIn("Example is a Digimon with armor.", description)
        self.assertIn("another opening paragraph", description)
        self.assertNotIn("EXCLUDED", description)
        self.assertNotIn("[1]", description)

    def test_multi_values_and_relationships(self):
        fields = self.record["fields"]
        self.assertEqual(fields["attribute"], ["Vaccine", "None", "Unidentified"])
        self.assertEqual(fields["type"], ["(Ja/En:) Holy Warrior", "(En:) Warrior"])
        self.assertEqual(fields["prior_forms"][0], "WarGreymon + MetalGarurumon")
        self.assertEqual(fields["next_forms"], ["Mastemon (w/ LadyDevimon)", "Another"])
        self.assertEqual(fields["variation"], ["Variant A", "Variant B"])
        self.assertEqual(len(fields["other_names"]), 2)
        self.assertNotIn("debut", fields)
        self.assertNotIn("partners", fields)

    def test_attack_pairing_and_missing_descriptions(self):
        self.assertEqual(self.record["attacks"], [
            {"name": "Fire (Flame)", "description": "Burns foes."},
            {"name": "Air Fire", "description": ""},
            {"name": "Ice", "description": "Freezes foes: completely."},
        ])
        self.assertTrue(any("Air Fire" in warning for warning in self.record["warnings"]))

    def test_export_keeps_columns_paired_and_missing_values_blank(self):
        second = parse_species(HTML, "Second", 124)
        second["fields"]["attribute"] = []
        second["attacks"] = []
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            export_results([self.record, second], [], output, 2)
            with (output / "digimon.csv").open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(rows[0]["attack_3_description"], "Freezes foes: completely.")
            self.assertEqual(rows[0]["attribute_2"], "None")
            self.assertEqual(rows[1]["attribute_2"], "")
            self.assertEqual(rows[1]["attack_3_name"], "")
            report = json.loads((output / "field_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["additional_fields"]["new_field"], "New Field")


if __name__ == "__main__":
    unittest.main()
