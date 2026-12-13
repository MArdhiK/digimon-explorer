# DigiFuse recipes

`digifuse_output/digifuse_recipes.csv` is separate from the species dataset.
Each row represents one recipe as listed on one chart linked from
[DigiFuse Charts](https://digimon.fandom.com/wiki/DigiFuse_Charts).

## Columns and interpretation

- `base_digimon`: the chart row's base, which can differ from the chart title.
- `additional_digimon_1`, etc.: participants in source order. Column count grows
  to fit the largest recipe; empty trailing cells mean no further participants.
- `result_digimon`: the result's displayed name, including unnamed combinations.
- `base_species_match` and `result_species_match`: matched names in the existing
  species CSV. Blank means no exact match was found, not proof of a new species.
- `base_text`, `additional_text`, `result_text`: original cell text without
  citation markers. These preserve requirements such as `(Multiple)` and other
  qualifiers; read them together with participant columns.
- `source_url`, `source_row`, `revision_id`, `references`: chart provenance.
  Source row counts include header and illustration rows.
- `recipe_id`: sequential identifier within this export; may change if the wiki
  inserts or reorders recipes in a future collection.
- `notes`: source caveats and any recovery of labels from merged image cells.

The same fusion may appear on several charts with different base participants.
Those source rows are intentionally retained. Different recipes yielding the
same result also remain separate. Combined forms used as ingredients are not
recursively expanded. Image-only rows are not recipes.
The Shoutmon X7F Superior Mode chart explicitly lists involved components,
rather than claiming to list a complete recipe. Its caveat is retained in
`notes`. The largest component list needs 117 additional-participant columns.
The Humans chart is included with its human in the base column. An unknown `?`
participant remains unknown, and an empty additional cell stays empty.

`recipes.json` retains article targets and source links for each participant,
plus species matches for additional participants. `missing_digimon.csv` lists
unique unmatched article targets or unlinked names across all three roles,
with occurrence counts and chart URLs. Matching uses normalized exact article
URLs or titles/names, without guessing redirects or aliases. Collectives,
humans, unnamed results, and aliases may therefore appear in this report.
Nothing is automatically added to `full_output/digimon.csv`.

`report.json` lists chart coverage, recipe counts, parsing warnings and fetch
failures. Unexpected table layouts are reported rather than silently treated
as complete data. `cache/` retains wiki API snapshots for repeatable offline use.

## Refresh and validation

```powershell
python -X utf8 -m scripts.scrape_digifuse
python -X utf8 -m scripts.scrape_digifuse --offline
python -X utf8 -m unittest tests.test_scrape_digifuse -v
```

Existing cached pages are reused. For fresh content, use a new output directory:

```powershell
python -X utf8 -m scripts.scrape_digifuse --output digifuse_fresh
```

Requests are sequential and at least 1.5 seconds apart. Failed pages can be
retried by rerunning; successful cached pages are reused. CSV files use UTF-8
with BOM, matching the species export convention.
