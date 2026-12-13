"""Persist public wiki snapshots and small image previews between cloud runs."""
import argparse
import base64
import csv
import io
import json
import zipfile
from pathlib import Path, PurePosixPath

from PIL import Image

FOLDERS = ("full_output", "groups_output", "digifuse_output")
ARCHIVE = "scraper_state/snapshot.zip"


def safe_member(name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
        raise ValueError("Unsafe snapshot path: " + name)
    if not path.parts or path.parts[0] not in FOLDERS:
        raise ValueError("Unexpected snapshot path: " + name)
    return path


def restore(root, archive):
    if not archive.is_file():
        raise ValueError("Incremental baseline missing: seed scraper_state/snapshot.zip from saved source data first")
    with zipfile.ZipFile(archive) as source:
        members = source.infolist()
        if sum(entry.file_size for entry in members) > 1024 * 1024 * 1024:
            raise ValueError("Snapshot exceeds 1 GiB extraction budget")
        # Validate the complete archive before writing any entries.
        for entry in members:
            safe_member(entry.filename)
            if (entry.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("Snapshot symlinks are not allowed")
        source.extractall(root)
    for name in ("full_output/records.json", "groups_output/group_records.json", "digifuse_output/recipes.json"):
        if not (root / name).is_file():
            raise ValueError("Incomplete baseline: " + name)


def pack(root, archive):
    portraits = {}
    with (root / "powerbi_report/data/Profiles.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["Portrait"]:
                portraits[row["Digimon ID"]] = base64.b64decode(row["Portrait"].split(",", 1)[1], validate=True)
    archive.parent.mkdir(parents=True, exist_ok=True)
    temporary = archive.with_suffix(".tmp")
    count = 0
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as target:
            for folder in FOLDERS:
                for path in sorted((root / folder).glob("*.json")) + sorted((root / folder).glob("*.csv")) + sorted((root / folder / "cache").glob("*.json")):
                    target.write(path, path.relative_to(root).as_posix())
                records_file = "records.json" if folder == "full_output" else "group_records.json"
                if folder == "digifuse_output":
                    continue
                records = json.loads((root / folder / records_file).read_text(encoding="utf-8"))
                written = set()
                for record in records:
                    relative = record.get("main_image_path")
                    if not relative or relative in written:
                        continue
                    name = (PurePosixPath(folder) / relative).as_posix()
                    safe_member(name)
                    picture = portraits.get("D" + str(record.get("page_id"))) if folder == "full_output" else None
                    if picture is None:
                        image_path = root / folder / relative
                        if not image_path.is_file():
                            continue
                        with Image.open(image_path) as image:
                            image.thumbnail((160, 160), Image.Resampling.LANCZOS)
                            stream = io.BytesIO()
                            image.convert("RGBA").save(stream, format="WEBP", quality=90)
                            picture = stream.getvalue()
                    # Preserve lookup filenames; Pillow identifies preview format from its header.
                    target.writestr(name, picture)
                    written.add(relative)
                    count += 1
        if temporary.stat().st_size > 95 * 1024 * 1024:
            raise ValueError("Snapshot exceeds repository budget (95 MiB); split state before publishing")
        temporary.replace(archive)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"Saved incremental baseline: {archive.stat().st_size / 1024 ** 2:.1f} MiB, {count} previews", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", action="store_true", required=True, help="Build a baseline from local raw snapshots")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    pack(root, root / ARCHIVE)
