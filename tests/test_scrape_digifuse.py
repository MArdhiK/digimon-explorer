import unittest

from scripts.scrape_digifuse import parse_chart


class RecipeParsingTests(unittest.TestCase):
    def parse(self, body):
        return parse_chart({'text': {'*': '<table><tr><th>Base</th><th>Additional Digimon</th><th>Result</th></tr>' + body + '</table>'}, 'revid': 10}, 'DigiFuse Charts/Test')

    def test_images_are_not_recipes_and_qualifiers_survive(self):
        rows, warnings = self.parse('''
          <tr><td><img alt="Base"/></td><td><img/></td><td><img/></td></tr>
          <tr><td><a href="/wiki/Shoutmon_%2B_Star_Sword">Shoutmon + Star Sword</a></td>
          <td><a href="/wiki/Ballistamon">Ballistamon</a>, <a href="/wiki/PawnChessmon_(White)">PawnChessmon (White)</a> (Multiple)</td>
          <td><a href="/wiki/Shoutmon_X4K">Shoutmon X4K</a><sup class="reference"><a href="#cite_note-1">[1]</a></sup></td></tr>''')
        self.assertEqual(len(rows), 1)
        self.assertEqual(warnings, [])
        self.assertEqual(rows[0]['base']['target'], 'Shoutmon + Star Sword')
        self.assertEqual(len(rows[0]['additional']), 2)
        self.assertIn('(Multiple)', rows[0]['additional_text'])
        self.assertEqual(rows[0]['result_text'], 'Shoutmon X4K')
        self.assertTrue(rows[0]['references'][0].endswith('#cite_note-1'))

    def test_unnamed_result_retained(self):
        rows, warnings = self.parse('<tr><td>A</td><td>B</td><td>"A + B"</td></tr>')
        self.assertEqual(rows[0]['result']['name'], '"A + B"')
        self.assertEqual(rows[0]['result']['target'], '')
        self.assertFalse(warnings)

    def test_ambiguous_structure_is_reported(self):
        rows, warnings = self.parse('<tr><td colspan="2">A</td><td>C</td></tr>')
        self.assertEqual(rows, [])
        self.assertEqual(len(warnings), 1)

    def test_shared_image_cells_use_following_explicit_labels(self):
        rows, warnings = self.parse('''
          <tr><td rowspan="3"><img/></td><td rowspan="3"><img/></td><td><img/></td></tr>
          <tr><td>First result</td></tr><tr><td><img/></td></tr>
          <tr><td>A</td><td>B</td><td>Second result</td></tr>''')
        self.assertFalse(warnings)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['base']['name'], 'A')
        self.assertEqual(rows[0]['additional'][0]['name'], 'B')
        self.assertTrue(rows[0]['notes'])

    def test_empty_additional_is_preserved(self):
        rows, warnings = self.parse('<tr><td>Dorulumon</td><td></td><td>Drill Cannon</td></tr>')
        self.assertEqual(rows[0]['additional'], [])
        self.assertFalse(warnings)

    def test_chart_caveat_is_retained(self):
        article = {'text': {'*': '<dl><dd><b>Note</b>: components only</dd></dl><table><tr><th>Base</th><th>Additional Digimon</th><th>Result</th></tr><tr><td>A</td><td>B</td><td>C</td></tr></table>'}}
        rows, _ = parse_chart(article, 'Test')
        self.assertIn('components only', rows[0]['notes'])

    def test_missing_table_is_failure(self):
        with self.assertRaises(ValueError):
            parse_chart({'text': {'*': '<p>Unrelated page</p>'}}, 'Test')


if __name__ == '__main__':
    unittest.main()
