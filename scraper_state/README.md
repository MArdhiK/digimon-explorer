# Incremental source baseline

`snapshot.zip` contains public DigimonWiki API snapshots, parsed records,
category/redirect metadata, and small image previews. It seeds cloud runs from
the project's existing saved data, rather than forcing another full crawl.
The initial baseline is not a new live verification of the wiki.

The refresh pipeline restores it into a separate work directory, checks live
article metadata in batches, and fetches HTML only when the revision/page identity
or a recorded `touched` value changes. It refreshes category discovery every run.
The complete Power BI tables are then rebuilt and validated before a new baseline
and datasets are published together. Full-resolution images are not included.

Preview files retain scraper lookup filenames; their image format may differ
from the filename extension. Pillow reads their actual format from the header.
For existing species, previews are copied from the already prepared report.

Do not edit ZIP entries by hand. Use `python -m scripts.scraper_state --seed` to create
a baseline from saved local source folders, or let a successful refresh replace
it. Failed runs must not replace the published baseline. See the
[automation guide](../docs/AUTOMATION_GUIDE.md) for source coverage and operational
limitations.
