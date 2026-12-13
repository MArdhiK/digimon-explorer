"""Download Microsoft's public PBIP/PBIR JSON schemas, including their references."""
import hashlib
import json
from pathlib import Path
from urllib.parse import urljoin, urldefrag, urlparse

import requests


ROOT = "https://developer.microsoft.com/json-schemas/"
SCHEMAS = [
    "fabric/pbip/pbipProperties/1.0.0/schema.json",
    "fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
    "fabric/item/report/definitionProperties/2.0.0/schema.json",
    "fabric/item/report/definition/versionMetadata/1.0.0/schema.json",
    "fabric/item/report/definition/report/3.3.0/schema.json",
    "fabric/item/report/definition/page/2.1.0/schema.json",
    "fabric/item/report/definition/pagesMetadata/1.1.0/schema.json",
    "fabric/item/report/definition/visualContainer/2.9.0/schema.json",
]


def references(value):
    if isinstance(value, dict):
        if "$ref" in value:
            yield value["$ref"]
        for child in value.values():
            yield from references(child)
    elif isinstance(value, list):
        for child in value:
            yield from references(child)


def fetch(output):
    queue, done = [ROOT + path for path in SCHEMAS], set()
    project = Path(__file__).resolve().parents[1] / "powerbi_report"
    for path in project.rglob("*"):
        if path.is_file() and path.suffix in {".json", ".pbip", ".pbir", ".pbism"} and ".pbi" not in path.parts:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and data.get("$schema", "").startswith(ROOT):
                queue.append(data["$schema"])
    manifest, unavailable = {}, []
    while queue:
        url = urldefrag(queue.pop(0))[0]
        if url in done:
            continue
        if not url.startswith(ROOT):
            raise ValueError("Unexpected schema host: " + url)
        path = output / urlparse(url).path.removeprefix("/json-schemas/")
        if path.exists():
            payload = path.read_bytes()
        else:
            response = requests.get(url, timeout=45)
            if response.status_code == 404:
                done.add(url)
                unavailable.append(url)
                continue
            response.raise_for_status()
            payload = response.content
        schema = json.loads(payload)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        done.add(url)
        manifest[url] = dict(path=path.relative_to(output).as_posix(), sha256=hashlib.sha256(payload).hexdigest())
        queue.extend(urldefrag(urljoin(url, ref))[0] for ref in references(schema) if not ref.startswith("#"))
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (output / "unavailable.json").write_text(json.dumps(unavailable, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {len(manifest)} Microsoft schemas to {output}; {len(unavailable)} native-version schemas not publicly available.")


if __name__ == "__main__":
    fetch(Path(__file__).resolve().parents[1] / "powerbi_schemas")
