"""Export source-preserving DigiFuse recipes, separate from the species list."""
from __future__ import annotations

import argparse
from scripts.incremental_wiki import check_pages, save_stats
import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

from bs4 import BeautifulSoup

from scripts.scrape_digimon import WikiClient, clean_fragment, text
from scripts.scrape_groups import normalize, page_url


def cell_entries(cell):
    """Use article links as boundaries; never split names on '+' or commas."""
    fragment = clean_fragment(cell)
    for image in fragment.find_all('img'):
        image.decompose()
    entries = []
    for anchor in fragment.select('a[href]'):
        path = urlparse(anchor['href']).path
        if not path.startswith('/wiki/') or ':' in path[6:]:
            continue
        title = unquote(path[6:]).replace('_', ' ')
        name = text(anchor)
        if name:
            entries.append({'name': name, 'target': title, 'source_url': page_url(title)})
    if not entries and text(fragment):
        entries.append({'name': text(fragment), 'target': '', 'source_url': ''})
    return entries


def parse_chart(article, requested_title):
    root = BeautifulSoup(article['text']['*'], 'html.parser')
    recipes, warnings = [], []
    tables = []
    for table in root.select('table'):
        headers = [text(c).casefold() for c in table.select('tr:first-child > th')]
        if headers in [['base', 'additional digimon', 'result'],
                       ['human', 'digimon', 'result'],
                       ['base', 'additional component', 'result']]:
            tables.append(table)
    if not tables:
        raise ValueError('No Base / Additional Digimon / Result table found')
    chart_notes = ' '.join(text(p) for p in reversed(tables[0].find_all_previous(['p', 'dd']))
                           if text(p).startswith('Note') and not p.find_parent('table'))
    for table in tables:
        grid, spans = [], {}
        for row_number, row in enumerate(table.find_all('tr', recursive=False) or table.select('tbody > tr'), 1):
            if row.find('th', recursive=False):
                continue
            cells, pending = {}, {}
            for col, (cell, remaining) in spans.items():
                cells[col] = cell
                if remaining > 1:
                    pending[col] = (cell, remaining - 1)
            col = 0
            for cell in row.find_all('td', recursive=False):
                while col in cells:
                    col += 1
                cells[col] = cell
                if int(cell.get('rowspan', 1)) > 1:
                    pending[col] = (cell, int(cell['rowspan']) - 1)
                col += 1
            spans = pending
            if set(cells) != {0, 1, 2} or any(c.get('colspan') for c in cells.values()):
                warnings.append({'row': row_number, 'reason': 'Unexpected table shape', 'text': text(row)})
                continue
            grid.append((row_number, row, [cells[c] for c in range(3)]))
        # Some charts merge image cells across both image and text rows. Resolve
        # those cells using the next explicit label in the same table column.
        image_labels = {}
        for col in range(3):
            pending_images = []
            for _, _, cells in grid:
                cell = cells[col]
                if cell.find('img'):
                    pending_images.append(cell)
                elif text(cell):
                    for image_cell in pending_images:
                        image_labels[id(image_cell)] = cell
                    pending_images = []
        for row_number, row, cells in grid:
            # Image rows alternate with recipe text rows. They are illustrations,
            # not extra recipes, and their alt labels are not species names.
            if not text(cells[2]):
                continue
            inferred = any(c.find('img') for c in cells[:2])
            cells = [image_labels.get(id(c), c) if c.find('img') else c for c in cells]
            base, additional, result = [cell_entries(c) for c in cells]
            if len(base) != 1 or len(result) != 1:
                warnings.append({'row': row_number, 'reason': 'Ambiguous participants', 'text': text(row)})
                continue
            references = []
            for sup in row.select('sup.reference'):
                a = sup.select_one('a[href]')
                if a:
                    references.append(page_url(requested_title) + a['href'])
            recipes.append({
                'base': base[0], 'additional': additional, 'result': result[0],
                'base_text': text(cells[0]), 'additional_text': text(cells[1]),
                'result_text': text(cells[2]), 'chart_title': requested_title,
                'source_url': page_url(requested_title), 'source_row': row_number,
                'revision_id': article.get('revid', ''), 'references': references,
                'notes': ' '.join(filter(None, [chart_notes, 'Base/additional labels recovered from shared image cells and the following explicit labels in the same columns.' if inferred else ''])),
            })
    return recipes, warnings


def export_csv(path, rows, fields):
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('digifuse_output'))
    parser.add_argument('--species', type=Path, default=Path('full_output/digimon.csv'))
    parser.add_argument('--offline', action='store_true')
    parser.add_argument('--incremental', action='store_true')
    args = parser.parse_args()
    client = WikiClient(args.output, delay=1.5, offline=args.offline, incremental=args.incremental)
    index = client.article('DigiFuse Charts')
    root = BeautifulSoup(index['text']['*'], 'html.parser')
    titles = list(dict.fromkeys(unquote(urlparse(a['href']).path[6:]).replace('_', ' ')
                               for a in root.select('a[href]')
                               if urlparse(a['href']).path.startswith('/wiki/DigiFuse_Charts/')))
    if not titles:
        raise ValueError('Index contains no linked charts')
    if args.incremental:
        check_pages(client, titles)
    recipes, failures, warnings, chart_counts = [], [], [], {}
    for i, title in enumerate(titles, 1):
        try:
            found, issues = parse_chart(client.article(title), title)
            recipes.extend(found)
            warnings.extend({'chart': title, **issue} for issue in issues)
            chart_counts[title] = len(found)
            print(f'[{i}/{len(titles)}] {title}: {len(found)} recipes', flush=True)
        except Exception as exc:
            failures.append({'chart': title, 'error': str(exc)})
            print(f'[{i}/{len(titles)}] FAILED {title}: {exc}', flush=True)
    with args.species.open(encoding='utf-8-sig', newline='') as stream:
        species = list(csv.DictReader(stream))
    by_name = {normalize(r['name']): r['name'] for r in species}
    by_url = {normalize(unquote(urlparse(r['source_url']).path)): r['name'] for r in species if r.get('source_url')}
    missing = {}
    def match(entity, role, recipe):
        matched = by_url.get(normalize(unquote(urlparse(entity['source_url']).path))) if entity['source_url'] else None
        matched = matched or by_name.get(normalize(entity['target'] or entity['name']))
        if not matched:
            key = entity['target'] or entity['name']
            entry = missing.setdefault(key, {'name': entity['name'], 'target': entity['target'], 'source_url': entity['source_url'], 'roles': set(), 'charts': set(), 'occurrences': 0})
            entry['roles'].add(role)
            entry['charts'].add(recipe['source_url'])
            entry['occurrences'] += 1
        return matched or ''
    maximum = max((len(r['additional']) for r in recipes), default=0)
    fields = ['recipe_id', 'base_digimon', 'base_species_match']
    fields += [f'additional_digimon_{i}' for i in range(1, maximum + 1)]
    fields += ['result_digimon', 'result_species_match', 'base_text', 'additional_text', 'result_text', 'notes', 'source_url', 'source_row', 'revision_id', 'references']
    output = []
    for number, recipe in enumerate(recipes, 1):
        recipe['recipe_id'] = f'DF{number:05d}'
        row = {'recipe_id': recipe['recipe_id'], 'base_digimon': recipe['base']['name'],
               'base_species_match': match(recipe['base'], 'base', recipe),
               'result_digimon': recipe['result']['name'],
               'result_species_match': match(recipe['result'], 'result', recipe)}
        for i, entity in enumerate(recipe['additional'], 1):
            row[f'additional_digimon_{i}'] = entity['name']
            entity['species_match'] = match(entity, 'additional', recipe)
        row.update({k: recipe[k] for k in ['base_text', 'additional_text', 'result_text', 'notes', 'source_url', 'source_row', 'revision_id']})
        row['references'] = ' | '.join(recipe['references'])
        output.append(row)
    missing_rows = [{**r, 'roles': ' | '.join(sorted(r['roles'])), 'charts': ' | '.join(sorted(r['charts']))}
                    for _, r in sorted(missing.items(), key=lambda item: normalize(item[0]))]
    export_csv(args.output / 'digifuse_recipes.csv', output, fields)
    export_csv(args.output / 'missing_digimon.csv', missing_rows, ['name', 'target', 'source_url', 'roles', 'occurrences', 'charts'])
    (args.output / 'recipes.json').write_text(json.dumps(recipes, ensure_ascii=False, indent=2), encoding='utf-8')
    report = {'fetched_at_utc': datetime.now(timezone.utc).isoformat(), 'index_url': page_url('DigiFuse Charts'),
              'charts_discovered': len(titles), 'charts_processed': len(chart_counts), 'recipes': len(recipes),
              'maximum_additional_participants': maximum, 'species_rows': len(species),
              'unmatched_unique_entries': len(missing), 'chart_recipe_counts': chart_counts,
              'failures': failures, 'warnings': warnings,
              'matching_note': 'Exact normalized source page URL or article title/name; redirects/aliases are not guessed. Unmatched entries may include collectives or unnamed combinations.'}
    (args.output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    if args.incremental:
        save_stats(client)
    print(json.dumps({k: v for k, v in report.items() if k not in {'chart_recipe_counts', 'matching_note'}}, ensure_ascii=False), flush=True)
    return 1 if failures or warnings else 0


if __name__ == '__main__':
    raise SystemExit(main())
