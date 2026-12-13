import tempfile
import unittest
from pathlib import Path

from scripts.scrape_appmon import CATEGORY, EXCLUDED, discover
from scripts.scrape_digimon import parse_species
from tests.test_scrape_digimon import HTML


class AppmonTests(unittest.TestCase):
    def test_misspelled_source_attack_heading(self):
        record = parse_species(HTML.replace('<b>Attacks</b>', '<b>Attcks</b>'), 'Example', excluded=EXCLUDED)
        self.assertEqual(record['attacks'][0]['name'], 'Fire (Flame)')
        self.assertNotIn('Burns foes', record['description'])

    def test_appmon_exclusions_remove_debut_and_do_not_change_digimon_defaults(self):
        fixture = HTML.replace('</aside>', '''
          <div class="pi-data"><h3 class="pi-data-label">Buddies</h3><div class="pi-data-value">Haru</div></div>
          <div class="pi-data"><h3 class="pi-data-label">Voice actors</h3><div class="pi-data-value">Actor</div></div>
          <div class="pi-data"><h3 class="pi-data-label">Grade</h3><div class="pi-data-value">Super</div></div>
          <div class="pi-data"><h3 class="pi-data-label">Power</h3><div class="pi-data-value">7500 in App Drive<br>11250 in App Drive DUO</div></div>
          </aside>''')
        appmon = parse_species(fixture, 'Example', excluded=EXCLUDED)
        for key in ['buddies', 'voice_actors', 'other_names']:
            self.assertNotIn(key, appmon['fields'])
        self.assertEqual(appmon['fields']['grade'], ['Super'])
        self.assertEqual(len(appmon['fields']['power']), 2)
        self.assertNotIn('debut', appmon['fields'])
        self.assertNotIn('debut', parse_species(fixture, 'Example')['fields'])

    def test_recursive_discovery_deduplicates_and_stops_category_cycles(self):
        with tempfile.TemporaryDirectory() as folder:
            class Client:
                cache = Path(folder)
                def api(self, **params):
                    if params['cmtitle'] == CATEGORY:
                        members = [{'pageid': 1, 'ns': 0, 'title': 'A'}, {'pageid': 3, 'ns': 14, 'title': 'Category:Child'}, {'pageid': 5, 'ns': 14, 'title': 'Category:Unreleased Appmon species'}]
                    else:
                        self_title = params['cmtitle']
                        if self_title == 'Category:Unreleased Appmon species':
                            raise AssertionError('Excluded subcategory must not be fetched')
                        members = [{'pageid': 1, 'ns': 0, 'title': 'A'}, {'pageid': 2, 'ns': 0, 'title': 'B'}, {'pageid': 4, 'ns': 14, 'title': CATEGORY}]
                    return {'query': {'categorymembers': members}}
            pages, categories = discover(Client())
            self.assertEqual([p['title'] for p in pages], ['A', 'B'])
            self.assertEqual(len(pages[0]['categories']), 2)
            self.assertEqual(len(categories), 2)


if __name__ == '__main__':
    unittest.main()
