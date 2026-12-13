"""Validate PBIR against cached Microsoft schemas and check all model bindings."""
import json
from pathlib import Path

from jsonschema import Draft7Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT7

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "powerbi_report"


def validate():
    manifest = json.loads((ROOT / "powerbi_schemas/manifest.json").read_text())
    registry = Registry()
    documents = {}
    for url, info in manifest.items():
        doc = json.loads((ROOT / "powerbi_schemas" / info["path"]).read_text(encoding="utf-8-sig"))
        documents[url] = doc
        resource = Resource.from_contents(doc, default_specification=DRAFT7)
        registry = registry.with_resource(url, resource)
        if doc.get("$id"):
            registry = registry.with_resource(doc["$id"], resource)
    checked, bindings, errors, unavailable = 0, 0, [], set()
    model = json.loads((PROJECT / "Digimon.SemanticModel/model.bim").read_text(encoding="utf-8"))
    columns = {t["name"]: {c["name"] for c in t["columns"]} for t in model["model"]["tables"]}
    for path in sorted(PROJECT.rglob("*")):
        if not path.is_file() or path.suffix not in {".json", ".pbip", ".pbir", ".pbism"} or ".pbi" in path.parts:
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if "$schema" in data:
            url = data["$schema"]
            if url not in documents:
                unavailable.add(url)
            else:
                for error in Draft7Validator(documents[url], registry=registry).iter_errors(data):
                    errors.append(str(path.relative_to(PROJECT)) + ": " + "/".join(map(str, error.absolute_path)) + " " + error.message)
                checked += 1
        if path.name == "visual.json":
            for role in data.get("visual", {}).get("query", {}).get("queryState", {}).values():
                for projection in role.get("projections", []):
                    expression = projection["field"]["Column"]
                    table, column = expression["Expression"]["SourceRef"]["Entity"], expression["Property"]
                    if column not in columns.get(table, set()):
                        errors.append(f"Invalid field binding: {table}.{column}")
                    bindings += 1
    for r in model["model"]["relationships"]:
        for side in ["from", "to"]:
            if r[side + "Column"] not in columns.get(r[side + "Table"], set()):
                errors.append("Invalid relationship: " + r["name"])
    if errors:
        raise ValueError("\n".join(errors[:30]))
    summary = dict(schema_files_checked=checked, field_bindings_checked=bindings, model_tables=len(columns),
                   status="available_schemas_and_all_bindings_passed" if unavailable else "schema_and_reference_checks_passed",
                   unavailable_native_schemas=sorted(unavailable), desktop_runtime="see_desktop_validation.json")
    (PROJECT / "validation.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    validate()
