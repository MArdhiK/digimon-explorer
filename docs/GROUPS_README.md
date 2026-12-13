# DigimonWiki groups scraper

`scripts/scrape_groups.py` scrapes every direct article entry in
[Category:Groups](https://digimon.fandom.com/wiki/Category:Groups), using the same
public wiki API and dependencies as the species scraper. The source category
currently contains 72 entries, including redirects and family categories.

## Run

After the setup in [README.md](../README.md), run:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.scrape_groups
```

This reads **`full_output/digimon.csv`** and its `cache/category.json` to compare
members against your existing species dataset. It does not modify that dataset.
The matching category cache is required to distinguish species missing from the
CSV from pages outside the species category. Use a different input if needed:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.scrape_groups --species-csv full_output/digimon.csv --output groups_output

# First five group entries only, in a separate folder:
.\.venv\Scripts\python.exe -X utf8 -m scripts.scrape_groups --limit 5 --output groups_sample

# Rebuild from cached pages, member resolutions and images without network:
.\.venv\Scripts\python.exe -X utf8 -m scripts.scrape_groups --offline

# All parser/comparison regression tests:
.\.venv\Scripts\python.exe -m unittest -v
```

## Results

| File inside `groups_output/` | Contents |
| --- | --- |
| `groups.csv` | One row per original category entry, opening description, numbered members, main image URL/path, source URLs |
| `images/` | Downloaded main group illustrations or emblems, when available |
| `members.csv` | One row per membership/relationship, including source section and species comparison |
| `missing_members.csv` | Every membership target not matched to a species CSV row, with reason and possible species counterpart |
| `group_report.json` | Counts, warnings, missing source data, request failures |
| `group_records.json` | Readable intermediate group records |
| `cache/` | API responses, category entries and redirect resolutions |

Repeated values use `member_1`, `member_2`, etc. Former/honorary members retain
their own numbered columns when explicitly labeled. Other relationships also
retain their labels: candidates, alternate forms, related Digimon, subordinates,
and the warrior table's child/human/beast/fusion/transcendent forms.
Column values use the linked article title where available, so the two displayed
"PawnChessmon" entries remain **PawnChessmon (Black)** and **PawnChessmon (White)**.
`members.csv` preserves both the original displayed name and target title.

## Boundaries and special cases

- Descriptions contain opening paragraphs only. Citation markers and stub
  banners are removed; fiction and development sections are excluded.
- Download only the main infobox image, or the lead illustration/emblem where
  there is no infobox image. Never substitute a membership-grid portrait for a
  missing main image. Membership grids are read for their captions, not their
  images. Some group pages have no main image at all; those cells remain blank.
- Each category entry keeps its original group name even when it redirects.
  Family redirects use their own section's description and emblem, rather than
  the generic Family introduction. Since these sections have no exhaustive
  membership lists, their members are taken from the existing species CSV's
  `family_*` columns. This is explicitly recorded as
  `evidence_source=species_csv_family_field`. It cannot discover family members
  absent from the input species dataset.
- Warrior subgroups redirect to Ten Legendary Warriors. The scraper expands
  table rowspans and filters the relevant alignment/element/form column. It
  leaves their description/image blank because the page supplies no separate
  opening description or main image for those subgroups.
- Vortex Warriors redirects to a membership section of Witchelny. Only that
  section's listed members are selected, not other Digimon from the parent page.
- Several organizations list humans as well as Digimon. Named member
  subsections and explicit main-article links are retained. Voice-actor lists
  are excluded. Names without a linked article remain unlinked and are flagged
  for review. A `/Partners` page is reported as a list page, not expanded into
  additional members. Narrative prose is not exhaustively mined for members.
- The X-Antibody page shows original forms alongside X forms. Its Original tab
  becomes `original_form_*`, rather than claiming those forms are X carriers.
- Stub articles can supply no description or membership information. The scraper
  keeps the group row and reports the missing data rather than inventing it.

## Understanding the species comparison

The script matches exact titles and page IDs, resolving real wiki redirects
before comparison. It does **not** broadly strip parentheses, which would merge
distinct species or color variants.

`missing_members.csv` contains missing **article matches**, so its row count is
not a count of newly discovered Digimon. Read its `status` column:

| Status | Meaning |
| --- | --- |
| `species_missing_from_csv` | Article is in the saved species-category list but has no CSV row |
| `character_page_species_present` | Seekers/Liberator character page differs from a species row that already exists; see `species_candidates` |
| `game_variant_no_species_row` | An NX game variant has no separate species row; its base species exists |
| `ambiguous_species_link` | Source links to a disambiguation page; candidate species require review |
| `partner_list_page` | Source links to an aggregate Partners page, not one species |
| `not_in_species_category` | Target is outside the saved species category: could be a human, other entity, or an unreleased/unseen species |
| `unlinked_name_needs_review` | Source names a member without a usable article link |
| `missing_wiki_page` | API says the linked article does not exist |
| `comparison_unresolved` | Target could not be resolved; inspect run errors before drawing conclusions |

Examples from the inspected run: **RookChessmon (White)** is listed under Chessmon
but is absent from the species CSV and direct species category. Its article says
it has not been officially released. **Antylamon** and **Justimon** links resolve
to disambiguation pages, so their variants are not silently assigned. Character
pages such as Ryudamon (Seekers) are distinct from the existing Ryudamon species.

The species input itself has 1,589 rows. Its existing report records a failed
Trailmon extraction; the groups scraper does not repair or alter species rows.

Requests are sequential with a 1.5-second minimum delay. Existing caches/images
are reused on reruns. Each run rewrites its selected group outputs, so use a
different output directory for partial runs or fresh snapshots. Missing source
content produces warnings; request failures produce exit code 1.
