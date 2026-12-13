# Pipeline checks

Run from the project root after installing `requirements.txt`.

The GitHub workflow runs the checks that protect incremental updates:

```powershell
python -m unittest tests.test_refresh_dataset tests.test_incremental_wiki -v
```

To run every check in a development checkout:

```powershell
python -m unittest discover -s tests -t . -v
```

Some integration checks require the saved raw source folders (`full_output`,
`groups_output`, and `digifuse_output`) and local image assets. These folders
are not included uncompressed in GitHub. Parser and pipeline safeguard tests
use their own small fixtures and run without scraping the website.

Tests are kept here to detect broken imports, duplicate data, incompatible CSV
columns, incorrect relationships, and failed updates before data is published.
They do not change the PBIX and are not copied into refresh workspaces.
