# Appmon dataset

`appmon_output/appmon.csv` contains one row per unique species page from
[Category:Appmon species](https://digimon.fandom.com/wiki/Category:Appmon_species)
excluding the Unreleased Appmon species subcategory. Attribute variations remain
separate pages. The export contains 149 unique pages. Category links themselves
are not species rows.

Included data:

- Article name and opening species description, preserving opening paragraphs.
- Each attack name and description in adjacent numbered columns. Alternate
  attack names remain attached to their main name.
- Every labeled main infobox field except Debut, Buddies, Voice actors, Other
  Names, and Gallery. Newly encountered labels are exported too.
- Main infobox artwork source URL, downloaded image path, download status,
  source page URL and page ID. Small header icons and galleries are excluded.

Repeated field values use numbered columns without an arbitrary limit.
Power values retain their context; fusion formulas remain intact and evolution
conditions stay attached to their form. Missing attack descriptions remain
blank and are reported, rather than invented. Descriptions are taken from the
species lead, not character biographies, Design or Fiction sections.

Image paths are relative to `appmon_output/`. CSV uses UTF-8 with BOM for Excel.
`records.json` retains arrays, revision IDs, warnings and source categories.
`field_report.json` records coverage, observed fields, failures and missing data.
`category_audit.json` records discovery and subcategory membership. Cached API
responses allow offline reproduction. Existing Digimon datasets are unchanged.

The export contains 149 rows, 149 downloaded images and 289 attacks.
74 attacks have source descriptions; 215 are names only. MiniCometmon has no
attack section. The six unreleased pages are excluded. Oujamon's source heading typo
`Attcks` is recognized so its two attacks are included. Warnings about
`Applink Attacks` identify subsection labels; their following attack lists
are included in the export.

```powershell
python -X utf8 -m scripts.scrape_appmon
python -X utf8 -m scripts.scrape_appmon --offline
python -X utf8 -m unittest tests.test_scrape_appmon tests.test_scrape_digimon -v
```

Reruns reuse cached articles and downloaded images, retrying failures. For a
fresh wiki snapshot, select a new output folder with `--output appmon_fresh`.
Requests run sequentially, at least 1.5 seconds apart. Inspect the field report
before treating the dataset as complete; failed requests cause a nonzero exit.
