"""Decode source images and prepare lossless PNG assets for later hosting."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image


def prepare(root, output, base_url=""):
    if base_url and (urlparse(base_url).scheme != "https" or not urlparse(base_url).netloc or urlparse(base_url).query or urlparse(base_url).fragment):
        raise ValueError("Asset base URL must be a plain HTTPS directory URL")
    with (root / "powerbi_data/Group.csv").open(encoding="utf-8-sig", newline="") as stream:
        groups = list(csv.DictReader(stream))
    source_groups = {r["group_name"]: r for r in json.loads((root / "groups_output/group_records.json").read_text(encoding="utf-8"))}
    records = json.loads((root / "full_output/records.json").read_text(encoding="utf-8"))
    items = [("digimon", "D" + str(r["page_id"]), r["name"], root / "full_output", r) for r in records]
    items.extend(("group", r["group_id"], r["name"], root / "groups_output", source_groups.get(r["name"], {})) for r in groups)
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    for kind, entity_id, name, source_root, record in items:
        relative = record.get("main_image_path", "")
        source = source_root / relative
        destination = output / (entity_id + ".png")
        row = dict(entity_type=kind, digimon_id=entity_id if kind == "digimon" else "",
                   group_id=entity_id if kind == "group" else "", name=name,
                   source_path=str(source.resolve()) if relative else "", source_format="", source_sha256="",
                   png_path="", png_sha256="", width="", height="", image_url="", status="missing_source", error="")
        if relative and source.is_file():
            try:
                row["source_sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
                with Image.open(source) as image:
                    row["source_format"] = image.format
                    pixels = image.convert("RGBA")
                    row["width"], row["height"] = pixels.size
                    pixels.save(destination, format="PNG", optimize=True)
                    with Image.open(destination) as saved:
                        saved.load()
                        if saved.format != "PNG" or saved.size != pixels.size or saved.convert("RGBA").tobytes() != pixels.tobytes():
                            raise ValueError("PNG pixel verification failed")
                row["png_path"] = str(destination.resolve())
                row["png_sha256"] = hashlib.sha256(destination.read_bytes()).hexdigest()
                row["image_url"] = base_url.rstrip("/") + "/" + destination.name if base_url else ""
                row["status"] = "url_assigned_not_network_verified" if base_url else "png_verified_hosting_required"
            except (OSError, ValueError) as exc:
                row["status"], row["error"] = "conversion_failed", str(exc)
        rows.append(row)
    rows.sort(key=lambda r: (r["entity_type"], r["digimon_id"], r["group_id"]))
    temporary_manifest = output / "manifest.csv.tmp"
    with temporary_manifest.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    temporary_manifest.replace(output / "manifest.csv")
    summary = {status: sum(r["status"] == status for r in rows) for status in sorted({r["status"] for r in rows})}
    print(json.dumps(summary, indent=2))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, default=Path("powerbi_assets"))
    parser.add_argument("--base-url", default="")
    args = parser.parse_args()
    prepare(args.root.resolve(), args.output.resolve(), args.base_url)
