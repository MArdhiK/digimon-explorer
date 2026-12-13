# Digimon Explorer

Explore Digimon profiles, groups, evolution relationships, and fusion recipes
from DigimonWiki (Fandom) in Power BI.

## Use the report

1. Download this repository with **Code > Download ZIP**, then extract it.
2. Open **[Digimon-v5.pbix](powerbi_report/Digimon-v5.pbix)** in Power BI Desktop.
3. In **Transform data**, change the `DataRoot` query to the extracted project
   folder containing `powerbi_report` and `powerbi_data`.
4. Choose **Close & Apply**, then **Refresh** and save your copy.

The PBIX contains a saved snapshot. Refresh loads the latest prepared CSVs from
your downloaded copy, including thumbnails. It does not scrape Fandom.

## Automatic updates

Cloudflare triggers GitHub Actions on **June 1 and December 1 at 09:17 WIB
(02:17 UTC)**. The next scheduled run is **June 1, 2027**. The pipeline checks
article metadata in batches, downloads only new or changed pages, validates the
complete dataset, and commits it to this repository.

The GitHub token is stored as a Cloudflare Secret and must be renewed before
expiration. The PBIX file itself is not rebuilt automatically.
See the [automation guide](docs/AUTOMATION_GUIDE.md) for setup and verified runs.

To update the dataset manually from an installed Python environment:

```powershell
python -m pip install -r requirements.txt
python refresh_dataset.py --publish
```

## Project layout

| Location | Contents |
| --- | --- |
| `powerbi_report/` | PBIX, editable report, and report CSVs |
| `powerbi_data/` | Normalized data, audit results, and version history |
| `scripts/` | Scrapers, data preparation, and report maintenance tools |
| `tests/` | Checks that protect the automated pipeline |
| `docs/` | Scraping, data, and automation guides |
| `automation/` | Cloudflare scheduler |
| `scraper_state/` | Compressed baseline for incremental updates |
| `powerbi_schemas/` | Cached schemas for report validation |

`refresh_dataset.py` remains the single update command. `data_corrections.csv`
contains approved corrections; `refresh_summary.json` records the latest run.
Tests are development tools and are not copied into refresh workspaces.

For development, see [test instructions](tests/README.md) and the
[scraper guide](docs/SCRAPING.md). Use maintenance tools as modules, for example
`python -m scripts.prepare_powerbi`.

Source data and artwork come from the linked wiki pages. This is an independent
portfolio project. Full-resolution images, local backups, older PBIX versions,
and uncompressed source caches are excluded from GitHub.
