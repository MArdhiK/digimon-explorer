"""Recover relationship citations from saved HTML only; never access the network."""
import json
import re
from html import unescape
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup
from scripts.scrape_digimon import field_key, field_values


def page_key(url):
    return unquote(urlsplit(url).path.removeprefix('/wiki/')).replace('_', ' ')


def normalized(value):
    return re.sub(r'\s+', ' ', value).strip()


class CachedEvidence:
    def __init__(self, root):
        self.entries = defaultdict(list)
        self.references = {}
        for folder in ('full_output/cache', 'digifuse_output/cache'):
            for path in sorted((Path(root) / folder).glob('*.json')):
                data = json.loads(path.read_text(encoding='utf-8'))
                if not isinstance(data, dict) or not isinstance(data.get('text'), dict):
                    continue
                self.add_page(data.get('title', ''), data['text'].get('*', ''))

    def add_page(self, title, html):
        # Parse only the infobox and reference list, not the full article body.
        refs = {}
        for match in re.finditer(r'<li\b[^>]*\bid="(cite(?:_|&#95;)note-[^"]+)"[^>]*>(.*?)</li>', html, re.S):
            ref = BeautifulSoup(match[2], 'html.parser')
            for back in ref.select('.mw-cite-backlink'):
                back.decompose()
            text = normalized(ref.get_text(' ', strip=True)).lstrip('↑ ').strip()
            contexts = list(dict.fromkeys(normalized(i.get_text(' ', strip=True)) for i in ref.select('i') if i.get_text(strip=True)))
            refs[unescape(match[1])] = {'Citation': text, 'Context': ' | '.join(contexts)}
        self.references[title] = refs
        start, end = html.find('<aside'), html.find('</aside>')
        if start < 0 or end < start:
            return
        box = BeautifulSoup(html[start:end + len('</aside>')], 'html.parser')
        for row in box.select('.pi-data'):
            label, value = row.select_one('.pi-data-label'), row.select_one('.pi-data-value')
            if label is None or value is None:
                continue
            kind = field_key(label.get_text(' ', strip=True))
            if kind not in {'prior_forms', 'next_forms', 'lateral_prior_forms', 'lateral_next_forms', 'lateral_forms', 'variation'}:
                continue
            for chunk in re.split(r'<br\s*/?>', value.decode_contents(), flags=re.I):
                fragment = BeautifulSoup(chunk, 'html.parser')
                values = field_values(fragment, kind)
                # Never attach a shared citation to individual ambiguous list entries.
                evidence = [refs[a['href'].lstrip('#')] for a in fragment.select('sup.reference a[href]') if a['href'].lstrip('#') in refs] if len(values) == 1 else []
                for raw in values:
                    self.entries[(title, kind, normalized(raw))].extend(evidence)

    @staticmethod
    def combine(evidence):
        return {'Citation': ' | '.join(dict.fromkeys(e['Citation'] for e in evidence if e['Citation'])),
                'Context': ' | '.join(dict.fromkeys(e['Context'] for e in evidence if e['Context'])) or 'Context Not Specified',
                'Review Status': 'Cached citation recovered; relationship not verified' if any(e['Citation'] for e in evidence) else 'Needs Review: no citation recovered'}

    def relationship(self, source, kind, raw):
        return self.combine(self.entries.get((page_key(source), kind, normalized(raw)), []))

    def recipe(self, recipe):
        if recipe['source_kind'] == 'infobox_prior_forms':
            return self.relationship(recipe['source_url'], 'prior_forms', recipe['raw_text'])
        refs = self.references.get(page_key(recipe['source_url']), {})
        links = json.loads(recipe.get('references') or '[]')
        return self.combine([refs[urlsplit(link).fragment] for link in links if urlsplit(link).fragment in refs])


RELATION_LABELS = {'prior_forms': 'Prior Forms', 'next_forms': 'Next Forms', 'lateral_prior_forms': 'Lateral Prior Forms',
                   'lateral_next_forms': 'Lateral Next Forms', 'lateral_forms': 'Lateral Forms', 'variation': 'Variations'}


def related_forms(relationships, evidence, names):
    rows = []
    for r in relationships:
        if r['relation_type'] not in RELATION_LABELS or r['match_status'] == 'excluded_by_correction':
            continue
        details = evidence.relationship(r['source_url'], r['relation_type'], r['raw_value'])
        condition = re.search(r'\(w/.*', r['raw_value'])
        rows.append({'Digimon ID': r['digimon_id'], 'Selected Digimon': names[r['digimon_id']],
                     'Relationship': RELATION_LABELS[r['relation_type']], 'Form': r['raw_value'],
                     'Requirements': condition[0] if condition else 'Not separately recorded',
                     **details, 'Source': r['source_url']})
    return rows


def enrich_recipes(catalog, sources, recipes, evidence):
    by_id = {r['recipe_id']: r for r in recipes}
    grouped = defaultdict(list)
    for source in sources:
        source.update(evidence.recipe(by_id[source['Source Record']]))
        grouped[source['Recipe ID']].append(source)
    for recipe in catalog:
        rows = grouped[recipe['Recipe ID']]
        recipe['Context'] = ' | '.join(dict.fromkeys(r['Context'] for r in rows if r['Context'] != 'Context Not Specified')) or 'Context Not Specified'
        recovered = sum(bool(r['Citation']) for r in rows)
        recipe['Review Status'] = (f'Cached citations recovered for {recovered}/{len(rows)} records; recipe not verified'
                                   if recovered else 'Needs Review: no citation recovered')
    return catalog, sources
