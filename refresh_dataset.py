"""Build a fresh dataset in isolation; publish only after all checks pass."""
import argparse
import csv
import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from scripts.scraper_state import ARCHIVE, FOLDERS, pack, restore

ROOT = Path(__file__).resolve().parent


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def validate_report_data(candidate, current):
    """Keep the existing PBIX's CSV contract and require complete profile IDs."""
    expected = sorted(current.glob("*.csv"))
    model_path = current.parent / "Digimon.SemanticModel/model.bim"
    if model_path.exists():
        model = json.loads(model_path.read_text(encoding="utf-8"))["model"]
        active = {table["name"] + ".csv" for table in model["tables"]}
        expected = [path for path in expected if path.name in active]
    if not expected:
        raise ValueError("Existing report CSVs are required as the schema contract")
    if {p.name for p in expected} != {p.name for p in candidate.glob("*.csv")}:
        raise ValueError("Report table set changed; review the PBIX before publishing")
    for old in expected:
        with old.open(encoding="utf-8-sig", newline="") as stream:
            old_columns = next(csv.reader(stream))
        with (candidate / old.name).open(encoding="utf-8-sig", newline="") as stream:
            new_columns = next(csv.reader(stream))
        if old_columns != new_columns:
            raise ValueError("Report columns changed: " + old.name)
    profiles = rows(candidate / "Profiles.csv")
    ids = [r["Digimon ID"] for r in profiles]
    if not ids or len(ids) != len(set(ids)) or not all(ids):
        raise ValueError("Empty or duplicate profile IDs")
    if any(len(r["Portrait"]) > 32000 for r in profiles):
        raise ValueError("Portrait exceeds Power BI cell limit")


def run(root, *, snapshot=False, publish=False, full=False):
    runs = root / ".refresh-runs"
    runs.mkdir(exist_ok=True)
    # Work only in a disposable copy; replace the baseline after successful validation.
    stage = Path(tempfile.mkdtemp(prefix="run-", dir=runs))
    print("Workspace:", stage, flush=True)
    shutil.copy2(root / "refresh_dataset.py", stage / "refresh_dataset.py")
    shutil.copytree(root / "scripts", stage / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(root / "data_corrections.csv", stage / "data_corrections.csv")
    if (root / "powerbi_data").exists():
        shutil.copytree(root / "powerbi_data", stage / "powerbi_data")

    def command(*args):
        subprocess.run([sys.executable, "-X", "utf8", "-m", "scripts." + args[0], *args[1:]], cwd=stage, check=True)

    if snapshot:
        if (root / ARCHIVE).is_file():
            restore(stage, root / ARCHIVE)
            command("scrape_digimon", "--all", "--offline", "--output", "full_output")
            command("scrape_groups", "--offline")
            command("scrape_digifuse", "--offline")
        else:
            for folder in FOLDERS:
                shutil.copytree(root / folder, stage / folder)
    else:
        if not full:
            restore(stage, root / ARCHIVE)
        options = [] if full else ["--incremental"]
        command("scrape_digimon", "--all", "--output", "full_output", *options)
        command("scrape_groups", *options)
        command("scrape_digifuse", *options)

    for filename, error_key in (
        ("full_output/field_report.json", "errors"),
        ("groups_output/group_report.json", "errors"),
        ("digifuse_output/report.json", "failures"),
    ):
        report = json.loads((stage / filename).read_text(encoding="utf-8"))
        if report.get(error_key):
            if snapshot and not publish:
                print("Rehearsal only: saved source has failures:", filename, flush=True)
            else:
                raise ValueError("Source failures require review: " + filename)
    # DigiFuse's CLI also rejects parser warnings in a live run.
    command("prepare_powerbi")
    command("build_powerbi_report", "--data-only")
    return finish(root, stage, snapshot=snapshot, publish=publish, full=full)


def finish(root, stage, *, snapshot, publish, full=False):
    """Validate prepared files before publishing; also usable for offline diagnosis."""
    audit = json.loads((stage / "powerbi_data/audit_report.json").read_text())
    if not audit["validation"] or not all(audit["validation"].values()):
        raise ValueError("Dataset validation failed")
    validate_report_data(stage / "powerbi_report/data", root / "powerbi_report/data")
    before = {r["digimon_id"] for r in rows(root / "powerbi_data/Digimon.csv")}
    after = {r["digimon_id"] for r in rows(stage / "powerbi_data/Digimon.csv")}
    # A disappearance may mean a category/layout change; do not silently drop species.
    if before - after:
        raise ValueError(f"{len(before - after)} existing species disappeared; review the source before publishing")
    summary = {
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_mode": "saved_snapshot" if snapshot else "full_scrape" if full else "incremental",
        "species": len(after), "added_species": sorted(after - before),
        "changes": dict(Counter(r["change_type"] for r in rows(stage / "powerbi_data/DatasetChanges.csv"))),
        "dataset_version": audit["dataset_version"],
        "pbix_updated": False,
        "scraping": {folder: json.loads((stage / folder / "incremental_report.json").read_text(encoding="utf-8"))
                     for folder in FOLDERS if not snapshot and (stage / folder / "incremental_report.json").exists()},
    }
    (stage / "refresh_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    if publish:
        # Pack before copying any published outputs, so archive failures are safe.
        pack(stage, stage / ARCHIVE)
        # GitHub publishes all files together in one commit after this command succeeds.
        for folder in ("powerbi_data", "powerbi_report/data"):
            shutil.copytree(stage / folder, root / folder, dirs_exist_ok=True)
        for name in ("data_build_summary.json",):
            shutil.copy2(stage / "powerbi_report" / name, root / "powerbi_report" / name)
        shutil.copy2(stage / "refresh_summary.json", root / "refresh_summary.json")
        (root / ARCHIVE).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(stage / ARCHIVE, root / ARCHIVE)
    print(json.dumps(summary, indent=2), flush=True)
    print("Published locally." if publish else "Validation complete; current dataset unchanged.")
    return stage


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-snapshot", action="store_true", help="Offline rehearsal using saved raw inputs")
    parser.add_argument("--publish", action="store_true", help="Copy validated results into the project")
    parser.add_argument("--full", action="store_true", help="Explicit full scrape instead of the default incremental update")
    args = parser.parse_args()
    if args.full and args.from_snapshot:
        parser.error("--full cannot be combined with --from-snapshot")
    run(ROOT, snapshot=args.from_snapshot, publish=args.publish, full=args.full)
