"""Scrape Appmon species, excluding unreleased species, into a separate dataset."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from scripts.scrape_digimon import WikiClient, export_results, parse_species

CATEGORY = 'Category:Appmon species'
EXCLUDED = {'debut', 'buddies', 'buddy', 'voice actors', 'voice actor', 'voice actor(s)', 'other names', 'other name', 'gallery'}
EXCLUDED_CATEGORIES = {'Category:Unreleased Appmon species'}
FIELDS = ['grade', 'app_name', 'attribute', 'power', 'prior_forms', 'next_forms', 'lateral_forms', 'digifuse_forms', 'variation', 'groups']


def discover(client):
    queue, visited, pages, categories = [CATEGORY], set(), {}, []
    while queue:
        title = queue.pop(0)
        if title in visited:
            continue
        visited.add(title)
        path = client.cache / ('appmon_category_' + hashlib.sha256(title.encode()).hexdigest()[:20] + '.json')
        if path.exists():
            members = json.loads(path.read_text(encoding='utf-8'))
        else:
            members, continuation = [], {}
            while True:
                result = client.api(action='query', list='categorymembers', cmtitle=title, cmlimit=500, **continuation)
                members.extend(result['query']['categorymembers'])
                continuation = result.get('continue', {})
                if not continuation:
                    break
            path.write_text(json.dumps(members, ensure_ascii=False, indent=2), encoding='utf-8')
        articles = [m for m in members if m['ns'] == 0]
        subcategories = [m['title'] for m in members if m['ns'] == 14]
        categories.append({'title': title, 'article_count': len(articles), 'subcategories': subcategories})
        for member in articles:
            entry = pages.setdefault(member['pageid'], {**member, 'categories': []})
            entry['categories'].append(title)
        queue.extend(category for category in subcategories if category not in EXCLUDED_CATEGORIES)
    return sorted(pages.values(), key=lambda p: p['title'].casefold()), categories


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('appmon_output'))
    parser.add_argument('--offline', action='store_true')
    args = parser.parse_args()
    client = WikiClient(args.output, delay=1.5, offline=args.offline)
    members, categories = discover(client)
    (args.output / 'category_audit.json').write_text(json.dumps({'categories': categories, 'excluded_categories': sorted(EXCLUDED_CATEGORIES), 'unique_articles': len(members), 'members': members}, ensure_ascii=False, indent=2), encoding='utf-8')
    records, errors, seen, aliases = [], [], set(), []
    try:
        for i, member in enumerate(members, 1):
            title = member['title']
            print(f'[{i}/{len(members)}] {title}', flush=True)
            try:
                article = client.article(title)
                canonical = article['title']
                if canonical in seen:
                    aliases.append({'requested': title, 'canonical': canonical})
                    continue
                html = article['text']
                record = parse_species(html['*'] if isinstance(html, dict) else html, canonical, article.get('pageid'), excluded=EXCLUDED)
                record['revision_id'] = article.get('revid')
                record['source_categories'] = member['categories']
                try:
                    client.download_image(record, species_prefix='appmon')
                except Exception as exc:
                    record['image_status'] = 'failed'
                    record['warnings'].append('Image download failed: ' + str(exc))
                    errors.append({'page': title, 'stage': 'image', 'error': str(exc)})
                records.append(record)
                seen.add(canonical)
            except Exception as exc:
                errors.append({'page': title, 'stage': 'article', 'error': str(exc)})
                print('  FAILED: ' + str(exc), flush=True)
    finally:
        export_results(records, errors, args.output, len(members), filename='appmon.csv', standard_fields=FIELDS)
        path = args.output / 'field_report.json'
        report = json.loads(path.read_text(encoding='utf-8'))
        report.update({'scope': 'Appmon species category, excluding the unreleased subcategory; opening description, attacks, main infobox fields and artwork.', 'excluded_fields': sorted(EXCLUDED), 'excluded_categories': sorted(EXCLUDED_CATEGORIES), 'categories': categories, 'duplicate_redirects': aliases})
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        client.session.close()
    print(f'Saved {len(records)} Appmon; {len(errors)} errors. Categories: {categories}', flush=True)
    return 1 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main())
