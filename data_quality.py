"""Correction rules, source samples, and immutable dataset version history."""
import csv
import hashlib
import json
from copy import deepcopy
from pathlib import Path
from urllib.parse import unquote

from bs4 import BeautifulSoup, SoupStrainer


def corrections(records, path):
    records = deepcopy(records)
    by_id = {"D" + str(r["page_id"]): r for r in records}
    excluded, applied, seen = set(), [], set()
    if not path.exists():
        return records, excluded, applied
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rules = list(csv.DictReader(stream))
    for rule in rules:
        if rule["status"] != "approved":
            continue
        cid = rule["correction_id"]
        if cid in seen:
            raise ValueError("Duplicate correction ID: " + cid)
        seen.add(cid)
        record = by_id.get(rule["digimon_id"])
        if not record or str(record["revision_id"]) != rule["expected_revision_id"]:
            raise ValueError("Stale correction revision: " + cid)
        values = record["fields"].get(rule["field"], [])
        if values.count(rule["old_value"]) != 1:
            raise ValueError("Stale or ambiguous correction value: " + cid)
        if not rule["reason"].strip() or not rule["evidence_url"].startswith("https://"):
            raise ValueError("Correction requires reason and source: " + cid)
        if rule["action"] == "exclude_value":
            excluded.add((rule["digimon_id"], rule["field"], rule["old_value"]))
        elif rule["action"] == "replace_value" and rule["new_value"].strip():
            values[values.index(rule["old_value"])] = rule["new_value"]
        else:
            raise ValueError("Invalid correction action: " + cid)
        applied.append(rule)
    return records, excluded, applied


TRACKED = {
    "Digimon": ["digimon_id"], "Group": ["group_id"],
    "Digivolution": ["from_id", "to_id"],
    "DigimonVariation": ["digimon_id", "variation_id", "source_url"],
    "DigimonProperty": ["digimon_id", "property_type", "value", "source_url"],
    "DigimonGroup": ["group_id", "digimon_id", "membership_type", "evidence_source", "section", "source_url"],
    "FusionPair": ["first_id", "second_id", "result_id"],
    "FusionRecipe": ["recipe_id"],
    "FusionIngredient": ["recipe_id", "ingredient_position"],
    "Alias": ["alias", "digimon_id"],
    "ConditionalEvolution": ["from_id", "to_id", "raw_value", "source_url"],
    "AppliedCorrection": ["correction_id"],
}


def snapshot(tables):
    result = {"schema_version": 1, "tables": {}}
    for name, fields in TRACKED.items():
        rows = tables.get(name, ([], []))[1]
        entries = {}
        for row in rows:
            identity = json.dumps([str(row.get(f, "")) for f in fields], ensure_ascii=False)
            entries[identity] = {k: str(v) for k, v in row.items()}
        result["tables"][name] = entries
    payload = json.dumps(result, sort_keys=True, ensure_ascii=False).encode()
    result["version_id"] = hashlib.sha256(payload).hexdigest()
    return result


def compare(previous, current):
    changes = []
    for name in sorted(set(previous["tables"]) | set(current["tables"])):
        before, after = previous["tables"].get(name, {}), current["tables"].get(name, {})
        for identity in sorted(set(before) | set(after)):
            old, new = before.get(identity), after.get(identity)
            if old == new:
                continue
            changes.append(dict(table_name=name, entity_key=identity,
                                change_type="added" if old is None else "removed" if new is None else "changed",
                                before_json=json.dumps(old, ensure_ascii=False, sort_keys=True),
                                after_json=json.dumps(new, ensure_ascii=False, sort_keys=True)))
    return changes


def version_changes(output, tables):
    """Prepare changes before writes. Commit history only after validation succeeds."""
    current = snapshot(tables)
    history = output / "history"
    latest = history / "latest.json"
    previous = None
    if latest.exists():
        pointer = json.loads(latest.read_text(encoding="utf-8"))
        version = pointer["version_id"]
        if version == current["version_id"]:
            delta_path = history / pointer.get("delta_file", current["version_id"] + ".changes.json")
            delta = json.loads(delta_path.read_text(encoding="utf-8"))
            return current, delta, None
        previous = json.loads((history / (version + ".json")).read_text(encoding="utf-8"))
    elif output.exists():
        old_tables = {}
        for name in TRACKED:
            path = output / (name + ".csv")
            if path.exists():
                with path.open(encoding="utf-8-sig", newline="") as stream:
                    old_tables[name] = ([], list(csv.DictReader(stream)))
        if old_tables:
            previous = snapshot(old_tables)
    delta = dict(previous_version=previous["version_id"] if previous else "",
                 current_version=current["version_id"], changes=compare(previous, current) if previous else [],
                 baseline=not bool(previous))
    return current, delta, previous


def commit_history(output, current, delta, previous=None):
    history = output / "history"
    history.mkdir(exist_ok=True)
    if previous:
        (history / (previous["version_id"] + ".json")).write_text(json.dumps(previous, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    delta_file = (delta["previous_version"] or "baseline") + "_" + current["version_id"] + ".changes.json"
    for name, value in [(current["version_id"] + ".json", current),
                        (delta_file, delta),
                        ("latest.json", dict(version_id=current["version_id"], delta_file=delta_file))]:
        (history / name).write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def sample_validation(root, tables):
    """Check selected facts against the cached HTML, independently of the wide CSV."""
    checks = [
        ("Agumon", "to", "Greymon", "ordinary"),
        ("Agumon", "to", "GeoGreymon", "ordinary"),
        ("Gabumon", "to", "Garurumon", "ordinary"),
        ("Greymon", "to", "MetalGreymon (Vaccine)", "ordinary"),
        ("Greymon", "to", "SkullGreymon", "ordinary"),
        ("WarGreymon", "to", "Omnimon", "conditional"),
        ("MetalGarurumon", "to", "Omnimon", "conditional"),
        ("Omnimon", "from", "WarGreymon", "fusion_components"),
    ]
    dims = {r["name"]: r for r in tables["Digimon"][1]}
    cache = {}
    for path in (root / "full_output/cache").glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict) and data.get("title") in {c[0] for c in checks}:
            cache[data["title"]] = data
    result = []
    for owner, field, target, kind in checks:
        data = cache.get(owner, {})
        soup = BeautifulSoup(data.get("text", {}).get("*", ""), "html.parser", parse_only=SoupStrainer("aside"))
        block = soup.select_one(f'[data-source="{field}"] .pi-data-value')
        excerpt = block.get_text(" ", strip=True) if block else ""
        href = "/wiki/" + dims[target]["source_url"].split("/wiki/")[-1]
        has_link = bool(block and any(unquote(node.get("href", "")) == unquote(href) for node in block.find_all("a")))
        a, b = dims[owner]["digimon_id"], dims[target]["digimon_id"]
        if kind == "ordinary":
            found = any(r["from_id"] == a and r["to_id"] == b for r in tables["Digivolution"][1])
        elif kind == "conditional":
            found = "w/" in excerpt and any(r["from_id"] == a and r["to_id"] == b for r in tables["ConditionalEvolution"][1])
        else:
            found = "+" in excerpt and any(r["result_id"] == a and r["result_name"] == owner and r["source_kind"] == "infobox_prior_forms" and "WarGreymon + MetalGarurumon" == r["raw_text"] for r in tables["FusionRecipe"][1])
        result.append(dict(owner=owner, target=target, expected_kind=kind,
                           status="supported_by_cached_source" if has_link and found else "needs_review",
                           source_url=dims[owner]["source_url"], revision_id=data.get("revid", ""), source_excerpt=excerpt))
    return result
