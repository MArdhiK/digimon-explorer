# Digimon Explorer

A Python data pipeline and Power BI report for exploring Digimon profiles,
groups, evolution relationships, and fusion recipes from DigimonWiki (Fandom).

## Open the Power BI report

1. Download this repository using **Code > Download ZIP**, then extract it.
2. Open `powerbi_report/Digimon-v5.pbix` in Power BI Desktop.
3. In **Transform data**, select the `DataRoot` query and change its text value
   to your extracted project folder (the folder containing `powerbi_report`).
4. Choose **Close & Apply**, then **Refresh** and save your copy.

The PBIX contains a saved data snapshot. Refresh imports the prepared CSVs from
your downloaded copy of the repository, including thumbnails. The report does
not scrape Fandom when a viewer opens or refreshes it.

## Dataset updates

The **Refresh Digimon dataset** GitHub Actions workflow checks the latest article
list and page metadata in batches, downloads only new or changed articles, then
prepares, validates, and commits the complete dataset. Unchanged articles and
image previews come from the versioned `scraper_state/snapshot.zip` baseline.
The deployed Cloudflare scheduler triggers this workflow on **June 1 and
December 1 at 02:17 UTC (09:17 WIB)**. Its scheduled handler successfully
dispatched GitHub Actions in a remote preview test on December 13, 2026.
The next scheduled run is June 1, 2027. See the automation guide for setup,
token renewal, known source issues, and how to check a run's outcome.

Uncompressed scraping folders, full-resolution images, local backups, and older
PBIX versions are excluded from this repository. The compressed baseline contains
public wiki snapshots and small image previews for incremental runs. Prepared
datasets and the latest PBIX are included. Source data and artwork come from the linked wiki pages;
this is an independent portfolio project.

## Scraper instructions

For GitHub publication, automatic dataset updates, and opening the Power BI
report with the latest downloaded data, see [AUTOMATION_GUIDE.md](AUTOMATION_GUIDE.md).

This commented Python script extracts species data from DigimonWiki's public
MediaWiki API and downloads each main infobox image. Regular article URLs returned
HTTP 403 during inspection; the API supplied the rendered article HTML successfully.
Requests fetches the API responses; Beautiful Soup parses the HTML. Scrapling and
Firecrawl are not required for this working API route.

## Setup on Windows (PowerShell)

Python 3.10 or newer is required.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Try the five-page sample

```powershell
.\.venv\Scripts\python.exe -X utf8 scrape_digimon.py
```

The default sample includes Ballistamon (the screenshot example), Agumon, Agumon X,
Angewomon, and Omnimon. Read `output/digimon.csv` and `output/field_report.json`
before collecting the complete category.

## Run the complete category

```powershell
.\.venv\Scripts\python.exe -X utf8 scrape_digimon.py --all --output full_output
```

This follows category API pagination, selects article pages, and processes every
direct member. Each variation that belongs to that category gets its own row;
Variations columns also list the names shown in each article's infobox. Links to
variations outside the category remain in those columns but are not followed.
Only direct category members are selected; subcategories are not crawled.

Other useful commands:

```powershell
# First 20 category entries, rather than the default representative sample:
.\.venv\Scripts\python.exe -X utf8 scrape_digimon.py --limit 20 --output first20

# Specific pages (quote titles containing spaces):
.\.venv\Scripts\python.exe -X utf8 scrape_digimon.py --pages "Agumon" "Agumon X" --output selected

# Re-parse the default sample using existing cached pages and images, without network:
.\.venv\Scripts\python.exe -X utf8 scrape_digimon.py --offline

# Local regression checks; no network needed:
.\.venv\Scripts\python.exe -m unittest -v
```

## Data included

- Article name and opening species description, preserving opening paragraphs.
  By user preference, explicitly listed Trailmon members use the general Trailmon
  opening description instead of their individual leads. Their original leads and
  the replacement's source URL are retained in `records.json`, with replacements
  listed in `field_report.json`.
- Attacks in adjacent `attack_1_name`, `attack_1_description`, etc. columns.
  Alternate/localized names stay with the attack name. Nested sub-attacks receive
  their own column pairs. Missing descriptions stay blank and appear in the report.
- Every labeled species-infobox field except Debut, Partners, Voice actors,
  Cards, and Gallery. This includes Level, Type, Attribute, Family, Groups,
  Prior forms, Next forms, Lateral forms, DigiFuse forms, and Variations.
- Additional fields discovered in the samples: Size, Title, Other Names,
  Lateral prior forms, and Lateral next forms. Additional labels are included
  automatically and listed in `field_report.json` for review.
- Main image source URL, downloaded image path, download status, source page
  URL, and page ID. Paths such as `images/digimon_agumon_....jpg` are relative to
  the output folder. The first main infobox figure is used; galleries and small
  title icons (such as the X-Antibody icon) are excluded.

Repeated values get numbered columns such as `attribute_1`, `attribute_2`, and
`attribute_3`. The maximum number encountered sets the column count; there is no
arbitrary limit. CSV is UTF-8 with a BOM for Excel compatibility, with proper
quoting for commas and multiline descriptions. Literal **None** is preserved;
absent data produces an empty cell.

Line breaks and lists separate values. Commas/slashes outside parentheses also
separate basic classifications (Level, Type, Attribute, Family). Fusion formulas
such as `WarGreymon + MetalGarurumon` remain one entry, and conditions such as
`(w/ LadyDevimon)` remain attached to the preceding form. Language qualifiers are
preserved. Citation markers and hidden helper text are removed.

The visible `DigiFuse Chart` link in an infobox is retained as an entry because
it appears in the requested section. Its linked chart is not expanded into
additional forms. Evolution lists are taken from the infobox, not inferred from
fiction or game sections elsewhere on the page.

## Output files and resuming

| Path within output folder | Purpose |
| --- | --- |
| `digimon.csv` | Final dataset |
| `images/` | Downloaded main images in the format returned by the server |
| `field_report.json` | Additional fields, missing descriptions, and request failures |
| `records.json` | Readable intermediate records, including revision IDs |
| `cache/` | Cached API article responses and category list |

Requests run sequentially, at least 1.5 seconds apart by default. Temporary server
errors and rate limits use bounded retries/backoff. Failures are reported rather
than silently omitted; any article or image failures produce exit code 1.

Re-running the **same command** reuses cached articles and existing images, and
retries failed downloads. Ctrl+C exports completed rows; rerun the same command
to continue using the cache. Each run rewrites the CSV/report for its selected
scope, so use separate output folders for different datasets. An existing CSV
should be closed in Excel before rerunning the script.

Caches are snapshots, not automatically refreshed. For fresh wiki content, use a
new `--output` folder. Offline mode requires that scope's pages/category list and
images to be cached already. Inspect the report after a full crawl: the five-page
sample cannot establish that every species article uses the same structure.

To apply the agreed Trailmon description rule to an existing dataset without
scraping all species again (requires cached Trailmon HTML):

```powershell
.\.venv\Scripts\python.exe -X utf8 scrape_digimon.py --update-trailmon-descriptions --offline --output full_output
```

API reference: [Category members](https://www.mediawiki.org/wiki/API:Categorymembers)
and [Parsing article content](https://www.mediawiki.org/wiki/API:Parsing_wikitext).

For group descriptions, members, main images, and comparison against the species
dataset, see [GROUPS_README.md](GROUPS_README.md).
