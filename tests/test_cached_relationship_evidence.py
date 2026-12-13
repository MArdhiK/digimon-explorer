import json
import unittest
from collections import defaultdict
from pathlib import Path

from scripts.cached_relationship_evidence import CachedEvidence, related_forms, enrich_recipes


class CachedEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence = CachedEvidence.__new__(CachedEvidence)
        cls.evidence.entries, cls.evidence.references = defaultdict(list), {}
        for path in Path('full_output/cache').glob('*.json'):
            data = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(data, dict) and data.get('title') in {'Omnimon', 'Omnimon Zwart'}:
                cls.evidence.add_page(data['title'], data['text']['*'])

    def test_agumon_gabumon_retains_specific_film_citation(self):
        item = self.evidence.relationship('https://digimon.fandom.com/wiki/Omnimon', 'prior_forms', 'Agumon + Gabumon')
        self.assertIn('Revenge of Diaboromon', item['Citation'])
        self.assertIn('Revenge of Diaboromon', item['Context'])
        self.assertNotIn('Our War Game', item['Citation'])
        self.assertIn('not verified', item['Review Status'])

    def test_zwart_lateral_direction_and_citations(self):
        source = 'https://digimon.fandom.com/wiki/Omnimon_Zwart'
        previous = self.evidence.relationship(source, 'lateral_prior_forms', 'Omnimon')
        following = self.evidence.relationship(source, 'lateral_next_forms', 'Omegamon Zwart Defeat')
        self.assertIn('Black Digitron', previous['Citation'])
        self.assertIn('Next Order', previous['Context'])
        self.assertIn('virus', following['Citation'])
        self.assertIn('Digimon Links', following['Context'])
        rows = related_forms([dict(digimon_id='Z', relation_type='lateral_prior_forms', raw_value='Omnimon', match_status='matched', source_url=source)], self.evidence, {'Z': 'Omnimon Zwart'})
        self.assertEqual(rows[0]['Relationship'], 'Lateral Prior Forms')
        self.assertEqual(rows[0]['Requirements'], 'Not separately recorded')

    def test_missing_citation_is_explicit_and_chart_fragment_resolves(self):
        missing = self.evidence.relationship('https://digimon.fandom.com/wiki/Omnimon', 'prior_forms', 'not recorded')
        self.assertEqual(missing['Context'], 'Context Not Specified')
        self.assertIn('Needs Review', missing['Review Status'])
        self.evidence.add_page('DigiFuse Charts/Test', '<li id="cite&#95;note-test-1"><span class="mw-cite-backlink">↑</span><i>Example Episode</i> [02]</li>')
        result = self.evidence.recipe(dict(source_kind='digifuse_chart', source_url='https://digimon.fandom.com/wiki/DigiFuse_Charts%2FTest', references='["https://digimon.fandom.com/wiki/DigiFuse_Charts%2FTest#cite_note-test-1"]'))
        self.assertEqual(result['Context'], 'Example Episode')


if __name__ == '__main__':
    unittest.main()
