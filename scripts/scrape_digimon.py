"""Download DigimonWiki species data and images, then export a wide CSV.

Start with: python -m scripts.scrape_digimon
Full category: python -m scripts.scrape_digimon --all

We use MediaWiki's public API because regular article URLs returned HTTP 403
during inspection. No account, Firecrawl subscription, browser, or LLM is needed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import mimetypes
import re
import sys
import time
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlparse

import requests
from scripts.incremental_wiki import check_pages, save_stats
from bs4 import BeautifulSoup, NavigableString, Tag

BASE_URL = "https://digimon.fandom.com"
API_URL = BASE_URL + "/api.php"
CATEGORY = "Category:Digimon_species"
SAMPLE_PAGES = ["Ballistamon", "Agumon", "Agumon X", "Angewomon", "Omnimon"]
EXCLUDED = {"debut", "partners", "partner", "voice actors", "voice actor", "cards", "gallery"}
STANDARD_FIELDS = [
    "level", "type", "attribute", "family", "groups", "prior_forms",
    "next_forms", "lateral_forms", "digifuse_forms", "variation",
]
USER_AGENT = "DigimonDataset/1.0 (personal species research; sequential requests)"


def field_key(label: str) -> str:
    """Turn a visible label into a predictable CSV column prefix."""
    key = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
    return {"variations": "variation", "group": "groups"}.get(key, key)


def clean_fragment(node: Tag | str) -> BeautifulSoup:
    """Work on a copy so removing citations never changes the original tree."""
    copy = BeautifulSoup(str(node), "html.parser")
    for item in copy.select("sup.reference, .mw-editsection, .t_nihongo_help, script, style"):
        item.decompose()
    for item in copy.select('[style]'):
        if item.attrs is not None and re.search(r"display\s*:\s*none", item.get("style", ""), re.I):
            item.decompose()
    return copy


def text(node: Tag | str) -> str:
    # Joining without an artificial separator preserves punctuation around links.
    return re.sub(r"\s+", " ", clean_fragment(node).get_text()).strip()


def unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


def split_top_level(value: str, separators: str, maxsplit: int = 0) -> list[str]:
    """Split delimiters outside parentheses, preserving qualifiers and conditions."""
    parts, start, depth = [], 0, 0
    for index, char in enumerate(value):
        if char in "([{":
            depth += 1
        elif char in ")]}" and depth:
            depth -= 1
        elif char in separators and depth == 0:
            parts.append(value[start:index].strip())
            start = index + 1
            if maxsplit and len(parts) >= maxsplit:
                return parts + [value[start:].strip()]
    return parts + [value[start:].strip()]


def field_values(node: Tag, key: str) -> list[str]:
    """Split actual line/list entries, not every hyperlink inside an entry."""
    copy = clean_fragment(node)
    for br in copy.find_all("br"):
        br.replace_with("\n")
    for li in copy.find_all("li"):
        li.insert_before(NavigableString("\n"))
        li.append(NavigableString("\n"))
    result = []
    for line in copy.get_text().splitlines():
        line = re.sub(r"\s+", " ", line).strip().lstrip("• ")
        if not line:
            continue
        # A condition belongs with its preceding form, not in another column.
        if result and (line.startswith("*") or re.fullmatch(r"\([^()]*\)", line)):
            result[-1] += " " + line.lstrip("* ")
            continue
        # Commas/slashes enumerate basic classifications. Do not split fusion
        # formulas, evolution conditions, or names/qualifiers in other fields.
        separators = ",/" if key in {"level", "type", "attribute", "family"} else ""
        result.extend(part for part in split_top_level(line, separators) if part)
    return unique(result)


def is_attack_heading(node: Tag) -> bool:
    return node.name in {"p", "h2", "h3", "h4", "div"} and text(node).lower().rstrip(":") in {
        "attacks", "attack", "attcks", "techniques", "special attacks",
    }


def opening_description(root: Tag) -> str:
    """Read only the lead, including malformed HTML with bare text siblings."""
    lead = BeautifulSoup("", "html.parser")
    for node in root.children:
        if isinstance(node, Tag):
            if is_attack_heading(node) or node.name in {"h2", "h3", "h4"} or node.get("id") == "toc":
                break
            classes = set(node.get("class", []))
            if node.name in {"aside", "table", "figure", "style", "script"} or classes & {
                "dablink", "hatnote", "metadata", "toc", "toclimit-2", "noprint", "portable-infobox",
            }:
                continue
            # Skip notice boxes/navigation containers; opening prose is normally
            # paragraphs or inline elements directly under mw-parser-output.
            if node.name == "div":
                continue
        clone = deepcopy(node)
        lead.append(clone)
        if isinstance(clone, Tag) and clone.name == "p":
            clone.append(NavigableString("\n\n"))
    cleaned = clean_fragment(str(lead))
    paragraphs = [re.sub(r"\s+", " ", p).strip() for p in cleaned.get_text().split("\n\n")]
    return "\n\n".join(p for p in paragraphs if p)


def extract_attacks(root: Tag, warnings: list[str]) -> list[dict]:
    """Read the species attack list, including nested attacks, without fiction."""
    attacks = []
    marker = next((n for n in root.find_all(["p", "h2", "h3", "h4", "div"])
                   if not n.find_parent("aside") and is_attack_heading(n)), None)
    if marker is None:
        warnings.append("No attack heading found; check this page manually.")
        return attacks
    for sibling in marker.next_siblings:
        if not isinstance(sibling, Tag):
            continue
        if sibling.name in {"h2", "h3", "h4"} or sibling.select_one("#toc") or sibling.get("id") == "toc":
            break
        if sibling.name not in {"ul", "ol"}:
            if text(sibling):
                warnings.append("Unrecognized content after attack heading: " + text(sibling)[:160])
            continue
        for li in sibling.find_all("li"):
            item = clean_fragment(li)
            # Nested list items become their own attacks; they must not leak into
            # the parent attack's description.
            for nested in item.select("ul, ol"):
                nested.decompose()
            entry = text(item)
            if not entry:
                continue
            # Ignore colons in translations/parenthetical language qualifiers.
            parts = split_top_level(entry, ":", maxsplit=1)
            name = parts[0].strip()
            description = ":".join(parts[1:]).strip()
            if not item.find(["b", "strong"]) and len(parts) == 1:
                warnings.append("Attack entry needs review: " + entry[:160])
            if not description:
                warnings.append("Attack has no description: " + name)
            attacks.append({"name": name, "description": description})
    return attacks


def parse_species(html: str, title: str, page_id: int | None = None, excluded: set[str] | None = None) -> dict:
    """Convert one API article HTML response into a structured Python record."""
    soup = BeautifulSoup(html, "html.parser")
    root = soup.select_one(".mw-parser-output") or soup
    infobox = root.select_one("aside.portable-infobox")
    if infobox is None:
        raise ValueError("No species infobox found; refusing to create an empty row.")
    fields, labels = {}, {}
    for row in infobox.select(".pi-data"):
        label, value = row.select_one(".pi-data-label"), row.select_one(".pi-data-value")
        if label is None or value is None:
            continue
        label_text = text(label)
        if label_text.lower() in (EXCLUDED if excluded is None else excluded):
            continue
        key = field_key(label_text)
        labels[key] = label_text
        fields[key] = unique(fields.get(key, []) + field_values(value, key))
    # Collapsed Variations / Groups / Other Names tables have captions rather
    # than pi-data-label elements. They exist in API HTML even while collapsed.
    for table in infobox.find_all("table"):
        caption = table.find("caption")
        if caption is None or text(caption).lower() in (EXCLUDED if excluded is None else excluded):
            continue
        key = field_key(text(caption))
        labels[key] = text(caption)
        values = [v for cell in table.select("td.pi-data-value") for v in field_values(cell, key)]
        fields[key] = unique(fields.get(key, []) + values)
    warnings = []
    description = opening_description(root)
    if not description:
        warnings.append("Opening description is empty.")
    image_link = infobox.select_one("figure.pi-image a[href]")
    image = infobox.select_one("figure.pi-image img")
    image_url = image_link.get("href", "") if image_link else ""
    if not image_url.startswith(("https://static.", "http://static.")) and image:
        image_url = image.get("data-src") or image.get("src", "")
    if not image_url:
        warnings.append("Main infobox image not found.")
    return {
        "name": title, "page_id": page_id,
        "source_url": BASE_URL + "/wiki/" + quote(title.replace(" ", "_"), safe="()"),
        "description": description, "fields": fields, "field_labels": labels,
        "attacks": extract_attacks(root, warnings),
        "main_image_url": urljoin(BASE_URL, image_url) if image_url else "",
        "main_image_path": "", "image_status": "pending" if image_url else "missing",
        "warnings": warnings,
    }


def apply_trailmon_description(record: dict, parent_article: dict) -> bool:
    """Use the general Trailmon lead for explicitly listed Trailmon members.

    This is a user-selected dataset rule. Preserve the member's original lead
    and description source in the internal records for traceability.
    """
    html = parent_article["text"]
    soup = BeautifulSoup(html["*"] if isinstance(html, dict) else html, "html.parser")
    root = soup.select_one(".mw-parser-output") or soup
    marker = next((h for h in root.find_all(["h2", "h3"])
                   if text(h.select_one(".mw-headline") or h).lower() == "trailmon species"), None)
    if marker is None:
        raise ValueError("Cannot find the Trailmon species list for description replacement.")
    members = set()
    for node in marker.next_siblings:
        if not isinstance(node, Tag):
            continue
        if node.name in {"h2", "h3"}:
            break
        for anchor in node.select('a[href^="/wiki/"]'):
            target = unquote(urlparse(anchor["href"]).path[len("/wiki/"):]).replace("_", " ")
            members.add(target)
    if record["name"] not in members:
        return False
    description = opening_description(root)
    if not description:
        raise ValueError("The general Trailmon description is empty; refusing replacement.")
    record.setdefault("original_description", record["description"])
    record["description"] = description
    record["description_source_url"] = BASE_URL + "/wiki/Trailmon"
    return True


class WikiClient:
    """Sequential requests, disk caching, and bounded backoff for the public API."""

    def __init__(self, output: Path, delay: float, offline: bool = False, incremental: bool = False):
        self.output = output
        self.cache = output / "cache"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.delay = delay
        self.offline = offline
        self.incremental = incremental
        self.checked_pages = set()
        self.incremental_stats = dict(metadata_requests=0, unchanged=0, new_or_changed=[],
                                      articles_downloaded=0, images_downloaded=0, records_reused=0)
        if incremental and offline:
            raise ValueError("Incremental checks require network access")
        self.last_request = 0.0
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})

    def get(self, url: str, **kwargs) -> requests.Response:
        if self.offline:
            raise RuntimeError("Offline mode: requested resource is not cached.")
        for attempt in range(3):
            time.sleep(max(0, self.delay - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            try:
                response = self.session.get(url, timeout=(15, 60), **kwargs)
                if response.status_code in {429, 500, 502, 503, 504}:
                    wait = response.headers.get("Retry-After", "")
                    response.close()
                    time.sleep(min(60, float(wait) if wait.isdigit() else 2 ** (attempt + 1)))
                    continue
                response.raise_for_status()
                return response
            except (requests.ConnectionError, requests.Timeout):
                if attempt == 2:
                    raise
                time.sleep(2 ** (attempt + 1))
        raise RuntimeError("Server remained unavailable or rate limited after three attempts.")

    def api(self, **params) -> dict:
        response = self.get(API_URL, params={"format": "json", **params})
        data = response.json()
        if "error" in data:
            raise RuntimeError(str(data["error"]))
        return data

    def category_pages(self) -> list[dict]:
        cache_path = self.cache / "category.json"
        if cache_path.exists() and not self.incremental:
            return json.loads(cache_path.read_text(encoding="utf-8"))
        pages, continuation = [], {}
        while True:
            result = self.api(action="query", list="categorymembers", cmtitle=CATEGORY,
                              cmnamespace=0, cmtype="page", cmlimit=500, **continuation)
            pages.extend(result["query"]["categorymembers"])
            continuation = result.get("continue", {})
            if not continuation:
                break
        cache_path.write_text(json.dumps(pages, ensure_ascii=False, indent=2), encoding="utf-8")
        return pages

    def article(self, title: str) -> dict:
        if self.incremental:
            check_pages(self, [title])
        digest = hashlib.sha256(title.encode("utf-8")).hexdigest()[:20]
        cache_path = self.cache / (digest + ".json")
        if cache_path.exists():
            return json.loads(cache_path.read_text(encoding="utf-8"))
        result = self.api(action="parse", page=title, prop="text|revid", redirects=1)["parse"]
        self.incremental_stats["articles_downloaded"] += 1
        cache_path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        return result

    def download_image(self, record: dict, species_prefix: str = "digimon") -> None:
        url = record["main_image_url"]
        if not url:
            return
        # Stable hash avoids collisions and Windows reserved/invalid filenames.
        slug = re.sub(r"[^a-z0-9]+", "_", record["name"].lower()).strip("_")[:70] or "species"
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:10]
        folder = self.output / "images"
        folder.mkdir(exist_ok=True)
        prefix = f"{species_prefix}_{slug}_{digest}"
        existing = next((p for p in folder.glob(prefix + ".*") if p.suffix != ".part" and p.stat().st_size), None)
        if existing:
            record["main_image_path"] = existing.relative_to(self.output).as_posix()
            record["image_status"] = "downloaded"
            return
        response = self.get(url)
        self.incremental_stats["images_downloaded"] += 1
        content_type = response.headers.get("Content-Type", "").split(";")[0].lower()
        if not content_type.startswith("image/") or not response.content:
            raise ValueError("Image URL returned non-image or empty content: " + content_type)
        suffix = mimetypes.guess_extension(content_type) or Path(urlparse(url).path.split("/revision/")[0]).suffix
        suffix = {".jpe": ".jpg", ".jpeg": ".jpg"}.get(suffix, suffix)
        if not re.fullmatch(r"\.[a-zA-Z0-9]{1,8}", suffix or ""):
            raise ValueError("Cannot determine image file extension.")
        destination = folder / (prefix + suffix)
        temporary = destination.with_suffix(".part")
        temporary.write_bytes(response.content)
        temporary.replace(destination)
        record["main_image_path"] = destination.relative_to(self.output).as_posix()
        record["image_status"] = "downloaded"


def export_results(records: list[dict], errors: list[dict], output: Path, requested: int, filename: str = "digimon.csv", standard_fields: list[str] | None = None, skipped_pages=None) -> None:
    """Calculate maximum list lengths before writing numbered CSV columns."""
    standard_fields = STANDARD_FIELDS if standard_fields is None else standard_fields
    counts = defaultdict(int)
    observed = {}
    for record in records:
        observed.update(record["field_labels"])
        for key, values in record["fields"].items():
            counts[key] = max(counts[key], len(values))
    keys = standard_fields + sorted(set(counts) - set(standard_fields))
    field_columns = [f"{key}_{index}" for key in keys for index in range(1, counts[key] + 1)]
    attack_count = max((len(r["attacks"]) for r in records), default=0)
    attack_columns = [f"attack_{index}_{part}" for index in range(1, attack_count + 1)
                      for part in ("name", "description")]
    columns = ["name", "description"] + field_columns + attack_columns + [
        "main_image_url", "main_image_path", "image_status", "source_url", "page_id",
    ]
    # utf-8-sig makes Japanese/accents readable when opening CSV in Excel.
    temporary = output / (filename + ".tmp")
    with temporary.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for record in records:
            row = {k: record[k] for k in columns if k in record and k not in {"fields", "attacks"}}
            for key, values in record["fields"].items():
                row.update({f"{key}_{i}": v for i, v in enumerate(values, 1)})
            for i, attack in enumerate(record["attacks"], 1):
                row.update({f"attack_{i}_{part}": attack[part] for part in ("name", "description")})
            writer.writerow(row)
    temporary.replace(output / filename)
    report = {
        "requested_pages": requested, "exported_rows": len(records),
        "downloaded_images": sum(r["image_status"] == "downloaded" for r in records),
        "observed_fields": observed,
        "additional_fields": {k: v for k, v in observed.items() if k not in standard_fields},
        "maximum_values_per_field": dict(counts),
        "errors": errors,
        "skipped_pages": skipped_pages or [],
        "description_overrides": {r["name"]: r["description_source_url"] for r in records
                                  if r.get("description_source_url")},
        "warnings": {r["name"]: r["warnings"] for r in records if r["warnings"]},
        "scope": "Species infobox and opening description/attacks only; no fiction or galleries.",
    }
    (output / "field_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    # Internal checkpoint preserves arrays for inspection; CSV is the final dataset.
    (output / "records.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--all", action="store_true", help="Scrape every direct species-category member.")
    scope.add_argument("--limit", type=int, help="Scrape the first N category members.")
    scope.add_argument("--pages", nargs="+", help='Specific titles, e.g. --pages "Agumon" "Agumon X"')
    scope.add_argument("--update-trailmon-descriptions", action="store_true",
                       help="Update existing records/CSV with the general Trailmon description only.")
    parser.add_argument("--output", type=Path, default=Path("output"), help="Output folder (default: output).")
    parser.add_argument("--delay", type=float, default=1.5, help="Minimum seconds between requests (default: 1.5).")
    parser.add_argument("--offline", action="store_true", help="Re-parse cached pages and reuse downloaded images only.")
    parser.add_argument("--incremental", action="store_true", help="Check current revisions; download only new/changed articles.")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1 or args.delay < 0:
        parser.error("--limit must be positive and --delay must be nonnegative.")
    args.output.mkdir(parents=True, exist_ok=True)
    client = WikiClient(args.output, args.delay, args.offline, args.incremental)
    if args.update_trailmon_descriptions:
        try:
            records = json.loads((args.output / "records.json").read_text(encoding="utf-8"))
            report = json.loads((args.output / "field_report.json").read_text(encoding="utf-8"))
            parent = client.article("Trailmon")
            changed = sum(apply_trailmon_description(record, parent) for record in records
                          if "trailmon" in record["name"].casefold())
            export_results(records, report.get("errors", []), args.output, report["requested_pages"])
            print(f"Updated {changed} Trailmon member descriptions in {args.output / 'digimon.csv'}.")
            return 0
        finally:
            client.session.close()
    records, errors, seen = [], [], set()
    skipped_pages = []
    previous_records = {}
    if (args.incremental or args.offline) and (args.output / "records.json").exists():
        previous_records = {r["page_id"]: r for r in json.loads((args.output / "records.json").read_text(encoding="utf-8"))}
    requested = 0
    interrupted = False
    try:
        if args.all or args.limit is not None:
            members = client.category_pages()
            titles = [p["title"] for p in members]
            if args.limit is not None:
                titles = titles[:args.limit]
        else:
            titles = args.pages or SAMPLE_PAGES
        titles = unique(titles)
        if args.incremental:
            print(f"Checking article metadata for {len(titles)} category entries...", flush=True)
            check_pages(client, titles)
        requested = len(titles)
        for index, title in enumerate(titles, 1):
            try:
                article = client.article(title)
                canonical = article["title"]
                if canonical in seen:
                    continue
                html = article["text"]
                if isinstance(html, dict):
                    html = html["*"]
                previous = previous_records.get(article.get("pageid"))
                if (previous and previous.get("revision_id") == article.get("revid")
                        and previous.get("name") == canonical
                        and title not in client.incremental_stats["new_or_changed"]):
                    record = deepcopy(previous)
                    client.incremental_stats["records_reused"] += 1
                else:
                    print(f"[{index}/{requested}] Parsing new/changed article: {title}", flush=True)
                    try:
                        record = parse_species(html, canonical, article.get("pageid"))
                    except ValueError as exc:
                        if canonical == "Trailmon" and str(exc) == "No species infobox found; refusing to create an empty row.":
                            skipped_pages.append(dict(page=canonical, revision_id=article.get("revid"),
                                                      reason="General Trailmon page has no species infobox; individual Trailmon species remain included."))
                            continue
                        raise
                record["revision_id"] = article.get("revid")
                if "trailmon" in canonical.casefold():
                    apply_trailmon_description(record, client.article("Trailmon"))
                try:
                    client.download_image(record)
                except (requests.RequestException, ValueError, RuntimeError, OSError) as exc:
                    record["image_status"] = "failed"
                    record["warnings"].append("Image download failed: " + str(exc))
                    errors.append({"page": title, "stage": "image", "error": str(exc)})
                records.append(record)
                seen.add(canonical)
            except (requests.RequestException, ValueError, KeyError, RuntimeError, OSError) as exc:
                errors.append({"page": title, "stage": "article", "error": str(exc)})
                print("  Failed: " + str(exc), file=sys.stderr)
    except KeyboardInterrupt:
        interrupted = True
        print("Interrupted; exporting completed rows. Cached articles/images can be reused.", file=sys.stderr)
    except (requests.RequestException, ValueError, KeyError, RuntimeError, OSError) as exc:
        errors.append({"stage": "discovery", "error": str(exc)})
        print("Discovery failed: " + str(exc), file=sys.stderr)
    finally:
        export_results(records, errors, args.output, requested, skipped_pages=skipped_pages)
        if args.incremental:
            save_stats(client)
        client.session.close()
    print(f"Saved {len(records)} rows to {args.output / 'digimon.csv'}; {len(errors)} errors.")
    print(f"Reused {client.incremental_stats['records_reused']} parsed records; downloaded {client.incremental_stats['articles_downloaded']} articles and {client.incremental_stats['images_downloaded']} images.")
    print(f"Field and missing-data report: {args.output / 'field_report.json'}")
    return 130 if interrupted else (1 if errors else 0)


if __name__ == "__main__":
    raise SystemExit(main())
