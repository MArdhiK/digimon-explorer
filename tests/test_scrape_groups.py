"""Offline checks for membership boundaries, redirects and comparison accuracy."""

import csv
import tempfile
import unittest
from pathlib import Path

from scripts.scrape_groups import export_groups, extract_members, parse_group
from bs4 import BeautifulSoup


def article(html, title="Example"):
    return {"title": title, "pageid": 10, "text": {"*": '<div class="mw-parser-output">' + html + '</div>'}}


class GroupTests(unittest.TestCase):
    def test_member_tables_expand_shared_headers_and_ignore_other_columns(self):
        root = BeautifulSoup('''<div><h2>Members</h2><table>
        <tr><th colspan="2">Digimon</th><th>Subordinates</th></tr>
        <tr><td><a href="/wiki/PawnChessmon_(Black)">PawnChessmon</a></td>
        <td><a href="/wiki/PawnChessmon_(White)">PawnChessmon</a></td>
        <td><a href="/wiki/Agumon">Agumon</a></td></tr></table>
        <h2>Fiction</h2><ul><li><a href="/wiki/Wrong">Wrong</a></li></ul></div>''', "html.parser").div
        members = extract_members(root, "Chessmon", [])
        self.assertEqual([m["target"] for m in members if m["membership_type"] == "member"],
                         ["PawnChessmon (Black)", "PawnChessmon (White)"])
        self.assertEqual(members[2]["membership_type"], "subordinate")
        self.assertNotIn("Wrong", [m["target"] for m in members])

    def test_gallery_member_names_but_never_gallery_images(self):
        data = article('''<p>A group.</p><h2>Members</h2>
        <div class="wikia-gallery"><img src="https://example.com/member.jpg">
        <div class="lightbox-caption"><a href="/wiki/Agumon">Agumon</a></div></div>
        <h3>Former members</h3><ul><li><a href="/wiki/Gabumon">Gabumon</a>: Left.</li></ul>''')
        record = parse_group(data, "Example", {}, [])
        self.assertEqual(record["description"], "A group.")
        self.assertEqual(record["main_image_url"], "")
        self.assertEqual([(m["target"], m["membership_type"]) for m in record["members"]],
                         [("Agumon", "member"), ("Gabumon", "former_member")])

    def test_family_redirect_uses_its_own_description_and_explicit_provenance(self):
        data = article('''<p>Generic family intro.</p><h2>List of Families</h2>
        <h3>Nature Spirits</h3><p>Nature description.</p>
        <h3>Deep Savers</h3><p>Different description.</p>''', "Family")
        record = parse_group(data, "Nature Spirits", {"fragment": "Nature Spirits"},
                             [{"name": "Agumon", "family_1": "Nature Spirits"},
                              {"name": "Gomamon", "family_1": "Deep Savers"}])
        self.assertEqual(record["description"], "Nature description.")
        self.assertEqual([m["name"] for m in record["members"]], ["Agumon"])
        self.assertEqual(record["members"][0]["evidence_source"], "species_csv_family_field")

    def test_warrior_subgroup_does_not_inherit_other_group_members(self):
        data = article('''<p>Parent description.</p><h2>Members</h2><table>
        <tr><td>Alignment</td><td>Ancient</td><td>Attribute</td><td>Human</td></tr>
        <tr><td>Five Warriors of Justice</td><td><a href="/wiki/AncientGreymon">AncientGreymon</a></td>
        <td>Warriors of Flame</td><td><a href="/wiki/Agunimon">Agunimon</a></td></tr>
        <tr><td>Five Warriors of Evil</td><td><a href="/wiki/AncientVolcanomon">AncientVolcanomon</a></td>
        <td>Warriors of Earth</td><td><a href="/wiki/Grumblemon">Grumblemon</a></td></tr></table>''', "Ten Legendary Warriors")
        record = parse_group(data, "Warriors of Flame", {}, [])
        self.assertEqual([m["target"] for m in record["members"]], ["AncientGreymon", "Agunimon"])
        self.assertEqual(record["description"], "")

    def test_stub_notice_and_voice_actors_are_not_group_content(self):
        stub = article('<center><table class="messagebox"><tr><td>Stub notice</td></tr></table></center>')
        self.assertEqual(parse_group(stub, "Example", {}, [])["description"], "")
        data = article('''<p>A group.</p><h2>Members</h2><h3>Hori and Jokermon</h3>
        <ul><li>Japanese: <a href="/wiki/Actor">Actor</a></li></ul>
        <p>Hori and her <a href="/wiki/Jokermon">Jokermon</a> are members.</p>''', "GIFT")
        record = parse_group(data, "GIFT", {}, [])
        self.assertEqual([m["name"] for m in record["members"]], ["Hori", "Jokermon"])

    def test_comparison_resolves_aliases_and_identifies_real_missing_species(self):
        record = parse_group(article('''<p>A group.</p><h2>Members</h2><ul>
        <li><a href="/wiki/Alias">Alias</a></li><li><a href="/wiki/Trailmon">Trailmon</a></li>
        <li><a href="/wiki/Human">Human</a></li></ul>'''), "Example", {}, [])
        resolved = {"Alias": {"title": "Agumon", "page_id": 1, "exists": True},
                    "Trailmon": {"title": "Trailmon", "page_id": 2, "exists": True},
                    "Human": {"title": "Human", "page_id": 3, "exists": True}}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            report = export_groups([record], resolved, {"agumon"}, {1}, {1, 2}, output,
                                   Path("species.csv"), [], 1)
            self.assertEqual(report["unmatched_entries"], 2)
            with (output / "missing_members.csv").open(encoding="utf-8-sig", newline="") as handle:
                missing = list(csv.DictReader(handle))
            self.assertEqual([r["status"] for r in missing], ["species_missing_from_csv", "not_in_species_category"])


if __name__ == "__main__":
    unittest.main()
