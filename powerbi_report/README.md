# Digimon Explorer

Open **Digimon-v5.pbix** for the gallery redesign, or **Digimon.pbip** for
the editable source project. The redesign has five main pages and supporting
Attacks, Related Forms and Find Recipe views; the PBIX includes the
imported data and thumbnails. No online publication has been performed.

## Pages

- **Overview:** search any part of a canonical name or alias, such as `war`.
  Connected name, level, attribute, type and group filters narrow a portrait/name
  gallery. Select a portrait, then View Details. Explore Group opens Groups.
- **Groups:** select a group to read its description and browse a portrait/name
  gallery of its members. Overview and Groups share the group selection.
  Select a member, then View Details. Member selection does not narrow the group
  selector or description. Missing descriptions display
  "Description unavailable in the current dataset."
  Descriptions match the saved group-article names exactly. Classification names
  without a matching saved article also use the unavailable message; aliases are
  not inferred. The current filter has 78 names, of which 52 match descriptions.
- **Digimon Details:** Profile shows the portrait, description, classification
  and variations. Attacks and Related Forms open separate focused views.
  Related Forms keeps prior, next, lateral prior, lateral next and variation
  labels distinct. Missing attack descriptions remain unavailable.
- **Fusion / Combine Two:** choose the first Digimon and one of its recorded
  partners. Results include all matching forms. The source-context panel shows
  recovered citations, recorded requirements and review status. **Find Recipe** opens the recipe
  view for combinations with any number of ingredients.
- **Fusion / Find Recipe:** choose a result, then a recipe. The complete formula,
  ingredient quantities and portraits, unique source count, context, requirements,
  review status and supporting citations are shown. Scroll the metadata/source
  tables to read longer entries. Evidence tables keep long citations on a single
  line; use their horizontal scrollbar to reach the full citation and source link.
  The supporting subpage is marked hidden in view mode; it remains visible
  as an extra tab while editing in Desktop.
- **Digivolution:** six cascading positions, plus requirement-note filtering and
  an independent previous-forms lookup. Multiple possible portraits can appear
  in an unselected stage; they are available alternatives, not a selected path.
  Explore Lateral Forms is an independent lookup. Its selected species is explicit;
  it does not follow a stage selection or add lateral edges to the evolution chain.

The portrait galleries synchronize the selected canonical Digimon name into all
three detail views. Those views display the selected name; Choose Digimon returns
to Overview to make a new selection. The Overview search dropdown narrows the
gallery; select the resulting portrait before opening View Details. There is
an example selection of Angemon in Angelic Army in the saved v5 file. Existing selections still form an intersection; use
Reset Filters to begin browsing a different group if a previous selection conflicts. The
fusion and evolution tables are intentionally independent of this selector.
Clear later selections before changing an earlier stage, or use **Reset
Filters** to begin again. The header has five explicit navigation buttons.
Attacks and Related Forms are reached from Digimon Details, and Find Recipe is
reached from Fusion. Supporting views remain visible as extra tabs while editing
in Desktop, but are hidden in reading view. In Desktop editing mode, hold Ctrl when clicking
navigation/action buttons; ordinary slicers do not need Ctrl.

## Source and scope

The model imports prepared local CSV files from this project. The DataRoot Power
Query expression currently points to `D:/JOB/Portfolio/Digimon`. If the folder is
moved, update that expression before Refresh. The main normalized dataset remains
in powerbi_data; report-specific tables and thumbnails are in this folder's data
subfolder. Original scraping outputs and full-resolution images are unchanged.

Images are small JPEG thumbnails embedded as data URIs in imported text columns.
The largest thumbnail text is below the 32,000-character build guard. This makes
the first Desktop version usable without setting up image hosting. The original
PNG assets are retained separately. Rendering in Power BI Service/mobile still
needs to be checked before online distribution.

The model has no DAX measures. CSV preparation, relationships, and Power Query
joins provide the first-version behavior. Some content uses scrollable native
tables instead of the exact card layout shown in the mockups.

Evolution paths combine wiki contexts and are not guaranteed to be valid within
a particular game/anime. “No mixed requirement notes” does not mean verified for
one medium. The filter applies to complete materialized paths; a valid shorter
prefix may be absent when its later continuation has requirement notes.

Only saved raw data and cached HTML were used for this revision. No scraping or
external source verification was performed. scripts/cached_relationship_evidence.py
recovers each infobox entry's footnotes and resolves saved DigiFuse reference
fragments. Citation titles are used as recorded context; no missing conditions
are inferred. A recovered citation is evidence, not verification of a playable
recipe. Unknown context is labeled Context Not Specified. Original normalized
tables in powerbi_data are retained; evidence enrichment is in report/data.
The saved-page pass recovered citations for 407 of 407 matched fusion evidence
records, with named context for 398. It also retains 4,617 related-form records,
including 308 lateral entries. See cached_evidence_audit.json for coverage.

Further source research is deferred. The fusion entries are recorded
relationships with mixed or unspecified media context, not universally verified
gameplay recipes. Missing conditions may affect which results apply.

WarGreymon + MetalGarurumon currently has four results in the prepared data:
Omnimon, Omnimon X, Omnimon Zwart, and Omnimon Shuangwu. These remain separate;
the report does not silently pick one as the only valid result. Recipe IDs keep
ingredients from different recipes separate.

Equivalent recipes are grouped by result, ingredient IDs and their quantities,
recorded requirements and explicit context. Ingredient order does not create a
new recipe. Source records remain in RecipeSources. A parser note about recovered
labels is retained as evidence without creating another recipe. Other notes are
treated conservatively as requirements. Unknown context is not invented.

CuteShoutmon has one two-ingredient recipe (Cutemon + Shoutmon), supported by
three distinct source pages. Shoutmon X7 has five matched recipe options with
2, 3, 3, 6 and 7 ingredients. Unresolved source recipes remain in the normalized
audit data and are not silently turned into complete recipes.

## Rebuilding

Close the report or save your changes before rebuilding. The generator rewrites
the report definition and its prepared CSV files; Desktop does not automatically
reload external changes. Desktop-authored changes should be backed up first.

```powershell
python -X utf8 -m scripts.build_powerbi_report
.\.venv\Scripts\python.exe -X utf8 -m scripts.validate_powerbi_report
```

For layout-only work with unchanged images, `--reuse-thumbnails` reuses previously
generated thumbnail strings when the profile CSV is newer than the source image.
Use a full rebuild if image-conversion settings have changed.

Open the project again in Desktop, then choose Refresh if a banner says some
tables have no data. Save after refresh so Desktop can retain its local cache.
The cache is user-specific and ignored by Git. Do not commit localSettings.json.

Rebuilding the project does not update an existing PBIX. Open the rebuilt project
in Desktop and use File > Save as > Browse this device > Power BI file (*.pbix)
to make a new standalone copy. Existing cached data can be viewed without the
original CSV files, but refreshing still requires the configured local sources.

The previous standalone **Digimon.pbix** remains the first version, and
**Digimon-v2.pbix** retains the earlier search/recipe layout. The project
was saved and backed up under powerbi_backups/before-rebuild-20261213 before this
rebuild. The Find Recipe layout was checked with CuteShoutmon and Shoutmon X7;
the seven-ingredient X7 option displays its full formula and all seven rows.

The first working Desktop pass was backed up in powerbi_backups before subsequent
layout refinements. validation.json records schema/reference checks; it does not
by itself prove runtime behavior. Desktop validation is recorded separately.
The native Desktop save used report schema 3.4.0, whose public schema URL returned
404 when checked. The validator explicitly lists this unavailable version while
validating available schema files and all model bindings. Desktop opened,
rendered, and saved the report successfully.

desktop_validation_v3.json records the saved v3 PBIX, archive integrity check,
and observed context/related-form checks. Some native visuals use schema 2.15.0,
which is not in the local schema cache; validation.json lists unavailable schema
versions explicitly while checking all field bindings and available schemas.

desktop_validation_v5.json records the saved gallery redesign, archive integrity,
and observed selection synchronization across the profile views. The saved example
is Angemon in Angelic Army. Navigation/reset action definitions were checked by
the project validator; Ctrl-click action behavior and Power BI Service were not
tested in this pass.
