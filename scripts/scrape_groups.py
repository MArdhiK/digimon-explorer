"""Scrape group descriptions, explicit membership lists, and main images.

Run: python -X utf8 -m scripts.scrape_groups
The species CSV is read for comparison only; it is never changed.
"""

from __future__ import annotations

from scripts.incremental_wiki import check_pages, save_stats

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from copy import deepcopy
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

import requests
from bs4 import BeautifulSoup, Tag

from scripts.scrape_digimon import BASE_URL, WikiClient, clean_fragment, field_key, opening_description, text


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", unquote(value)).replace("_", " ").split()).casefold()


def page_url(title: str) -> str:
    return BASE_URL + "/wiki/" + quote(title.replace(" ", "_"), safe="()")


def heading(node: Tag) -> str:
    return text(node.select_one(".mw-headline") or node).strip().rstrip(":")


def links(node: Tag) -> list[dict]:
    """Return article links, excluding image files, citations and navigation."""
    result = []
    for anchor in node.select("a[href], span.new[title]"):
        if anchor.find("img") or anchor.find_parent("sup"):
            continue
        href = anchor.get("href", "")
        if anchor.name == "span":
            target = anchor["title"].removesuffix(" (page does not exist)")
        else:
            parsed = urlparse(href)
            if parsed.netloc and parsed.netloc != "digimon.fandom.com":
                continue
            if not parsed.path.startswith("/wiki/"):
                continue
            target = unquote(parsed.path[len("/wiki/"):]).replace("_", " ")
        if target.split(":")[0] in {"File", "Image", "Category", "Card", "Template", "Help", "Special", "Gallery", "User", "Talk"}:
            continue
        if text(anchor):
            result.append({"name": text(anchor), "target": target, "source_url": page_url(target)})
    return result


def section_root(root: Tag, fragment: str) -> Tag:
    """Copy just the redirect's target section, never the entire destination."""
    marker = next((n for n in root.find_all(["h2", "h3", "h4"])
                   if normalize(heading(n)) == normalize(fragment)), None)
    if marker is None:
        raise ValueError("Redirect target section not found: " + fragment)
    selected = BeautifulSoup('<div class="mw-parser-output"></div>', "html.parser").div
    level = int(marker.name[1])
    for node in marker.next_siblings:
        if isinstance(node, Tag) and re.fullmatch(r"h[2-6]", node.name) and int(node.name[1]) <= level:
            break
        selected.append(deepcopy(node))
    return selected


def main_image(root: Tag) -> str:
    """Use the infobox figure or a lead illustration, never a member grid."""
    figure = root.select_one("aside figure.pi-image")
    if figure is None:
        for node in root.children:
            if not isinstance(node, Tag):
                continue
            if re.fullmatch(r"h[2-6]", node.name) or node.get("id") == "toc" or node.select_one("#toc"):
                break
            if node.name == "figure" or "thumb" in node.get("class", []):
                figure = node
                break
    if figure is None:
        return ""
    anchor = figure.select_one('a[href*="static.wikia.nocookie.net"]')
    if anchor:
        return anchor["href"]
    image = figure.find("img")
    if image:
        return image.get("data-src") or image.get("src", "")
    return ""


def table_grid(table: Tag) -> list[list[Tag | None]]:
    """Expand rowspan/colspan so warrior subgroup rows keep their alignment."""
    grid, occupied = [], {}
    rows = [r for r in table.find_all("tr") if r.find_parent("table") is table]
    for row_index, row in enumerate(rows):
        column = 0
        for cell in row.find_all(["td", "th"], recursive=False):
            while (row_index, column) in occupied:
                column += 1
            width, height = int(cell.get("colspan", 1)), int(cell.get("rowspan", 1))
            for y in range(row_index, row_index + height):
                for x in range(column, column + width):
                    occupied[y, x] = cell
            column += width
        width = max((x for y, x in occupied if y == row_index), default=-1) + 1
        grid.append([occupied.get((row_index, x)) for x in range(width)])
    return grid


def membership_kind(label: str, default: str = "member") -> str:
    label = label.casefold()
    if "former" in label or "previous" in label:
        return "former_member"
    if "honorar" in label:
        return "honorary_member"
    if "candidate" in label:
        return "candidate"
    if "related" in label:
        return "related_digimon"
    if "alternate" in label:
        return "alternate_form"
    if "subordinate" in label:
        return "subordinate"
    return default


def membership_heading(label: str) -> bool:
    return bool(re.search(r"member|candidate|related digimon|notable combat|^types$|^list of (dramon|legend-arms|x-antibody carriers)|^digimon used by|^super demon lords$", label, re.I))


def extract_members(root: Tag, group_name: str, warnings: list[str]) -> list[dict]:
    """Read membership sections only; ignore fiction, references and navboxes."""
    members, seen = [], set()

    def add(items: list[dict], kind: str, context: str):
        for item in items:
            key = (normalize(item["target"] or item["name"]), kind)
            if key not in seen:
                seen.add(key)
                members.append({**item, "membership_type": kind, "section": context,
                                "evidence_source": "group_article"})

    active = False
    level = 2
    kind = "member"
    context = ""
    found_sections = False
    narrative_heading = ""
    for node in root.children:
        if not isinstance(node, Tag):
            continue
        if re.fullmatch(r"h[2-6]", node.name):
            label, this_level = heading(node), int(node.name[1])
            if membership_heading(label):
                active, found_sections, level = True, True, this_level
                kind = membership_kind(label)
                context, narrative_heading = label, ""
            elif active and this_level <= level:
                active = False
            elif active:
                kind = membership_kind(label, membership_kind(context))
                narrative_heading = label
                # These organization articles use named character subsections
                # rather than a membership table. Preserve unlinked names as
                # names, not guessed wiki URLs. Never collect voice-actor lists.
                if group_name in {"GIFT", "Light Fang", "Night Claw"} and label != "Digimon Card Game":
                    candidates = []
                    for following in node.next_siblings:
                        if isinstance(following, Tag) and re.fullmatch(r"h[2-6]", following.name):
                            break
                        if isinstance(following, Tag) and following.name in {"p", "dl", "b"}:
                            candidates.extend(links(following))
                            if following.name == "p" and text(following):
                                break
                    for name in re.split(r",\s*(?:and\s+)?|\s+and\s+", label.removesuffix(" and Partners")):
                        matched = next((m for m in candidates if normalize(m["name"]) == normalize(name)), None)
                        add([matched or {"name": name, "target": "", "source_url": page_url(group_name) + "#" + quote(label.replace(" ", "_"))}], kind, context + " / " + label)
            continue
        if not active:
            continue
        # Members sometimes have an unnumbered subheading such as "Former
        # members" or "Natural carriers" inside a definition list.
        dt = node.find("dt") if node.name == "dl" else None
        if dt and not node.find("dd"):
            label = text(dt)
            kind = membership_kind(label, membership_kind(context))
            narrative_heading = label
            continue
        # Gallery captions are membership DATA. Their images are not downloaded.
        for caption in node.select(".lightbox-caption, .gallerytext"):
            items = links(caption)
            if not items and text(caption):
                items = [{"name": text(caption), "target": "", "source_url": ""}]
            caption_kind = membership_kind(text(caption), kind)
            tab = caption.find_parent(class_="wds-tab__content")
            if tab and group_name == "X-Antibody":
                tabber = tab.find_parent(class_="tabber")
                tabs = tabber.select(".wds-tab__content") if tabber else []
                if len(tabs) > 1 and tab is tabs[1]:
                    caption_kind = "original_form"
            add(items, caption_kind, context + (" / " + narrative_heading if narrative_heading else ""))
        tables = [node] if node.name == "table" else node.find_all("table")
        for table in tables:
            if set(table.get("class", [])) & {"navbox", "metadata", "boilerplate"}:
                continue
            grid = table_grid(table)
            if not grid:
                continue
            headers = [text(c).casefold() if c else "" for c in grid[0]]
            if "ancient" in headers and "alignment" in headers:
                # All warrior subgroups redirect to this shared table. Filter
                # its expanded rows before reading the correct role columns.
                for row in grid[1:]:
                    cells = {h: c for h, c in zip(headers, row) if c is not None}
                    if group_name.startswith("Five Warriors") and group_name not in text(cells.get("alignment", "")):
                        continue
                    if group_name.startswith("Warriors of") and group_name not in text(cells.get("attribute", "")):
                        continue
                    if group_name in {"Fusion-species", "Transcendent-species"}:
                        key = "fusion" if group_name == "Fusion-species" else "transcendent"
                        if key in cells:
                            add(links(cells[key]), kind, context + " / " + key)
                    else:
                        if "ancient" in cells:
                            add(links(cells["ancient"]), kind, context + " / Ancient")
                        for key in ("child", "human", "beast", "fusion", "transcendent"):
                            if key in cells:
                                add(links(cells[key]), key + "_form", context + " / " + key)
                continue
            if "digimon" not in headers and "name" not in headers:
                if links(table):
                    warnings.append("Unrecognized membership table: " + " | ".join(headers)[:180])
                continue
            primary = headers.index("digimon") if "digimon" in headers else headers.index("name")
            for row in grid[1:]:
                for index, cell in enumerate(row):
                    if cell is None or index >= len(headers):
                        continue
                    if headers[index] == headers[primary]:
                        add(links(cell), kind, context)
                    elif any(word in headers[index] for word in ("alternate", "subordinate", "former", "honorar")):
                        add(links(cell), membership_kind(headers[index]), context + " / " + headers[index])
        if node.name == "dl" and "main article" in text(node).casefold():
            add(links(node), kind, context)
        if node.name in {"ul", "ol"}:
            if re.match(r"^(Japanese|English|Voice actors?)\s*:", text(node), re.I):
                continue
            for li in node.find_all("li", recursive=False):
                copy = clean_fragment(li)
                for nested in copy.select("ul, ol"):
                    nested.decompose()
                items = links(copy)
                # In descriptive list entries, only the initial linked subject
                # is a member. Later links describe encounters or partners.
                if ":" in text(copy):
                    items = items[:1]
                add(items, membership_kind(text(copy), kind), context)
        if narrative_heading and node.name == "dl":
            add(links(node), kind, context + " / " + narrative_heading)
    if not found_sections:
        warnings.append("No explicit membership section found.")
    elif not members:
        warnings.append("Membership section contains no extractable member entries.")
    return members


class GroupClient(WikiClient):
    def group_pages(self) -> list[dict]:
        path = self.cache / "groups_category.json"
        if path.exists() and not self.incremental:
            return json.loads(path.read_text(encoding="utf-8"))
        rows, continuation = [], {}
        while True:
            data = self.api(action="query", list="categorymembers", cmtitle="Category:Groups",
                            cmlimit=500, cmprop="ids|title|type", **continuation)
            rows.extend(data["query"]["categorymembers"])
            continuation = data.get("continue", {})
            if not continuation:
                break
        path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        return rows

    def resolve(self, titles: list[str]) -> dict[str, dict]:
        """Resolve aliases by actual API redirects, never by stripping suffixes."""
        path = self.cache / "resolved_titles.json"
        cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        missing = list(dict.fromkeys(t for t in titles if t and t not in cache))
        for start in range(0, len(missing), 40):
            batch = missing[start:start + 40]
            data = self.api(action="query", titles="|".join(batch), redirects=1, prop="info")["query"]
            redirects = {r["from"]: r for r in data.get("redirects", [])}
            normalized = {r["from"]: r["to"] for r in data.get("normalized", [])}
            pages = {p["title"]: p for p in data["pages"].values()}
            for title in batch:
                current, fragment, visited = normalized.get(title, title), "", set()
                while current in redirects and current not in visited:
                    visited.add(current)
                    redirect = redirects[current]
                    current = redirect["to"]
                    fragment = redirect.get("tofragment", fragment)
                page = pages.get(current, {})
                cache[title] = {"title": current, "fragment": fragment,
                                "page_id": page.get("pageid"), "exists": "missing" not in page and bool(page)}
            path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
        return {title: cache[title] for title in titles if title}


def load_species(path: Path) -> tuple[list[dict], set[str], set[int]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    names, ids = set(), set()
    for row in rows:
        names.add(normalize(row["name"]))
        if row.get("page_id"):
            ids.add(int(row["page_id"]))
        url = row.get("source_url", "")
        if "/wiki/" in url:
            names.add(normalize(url.split("/wiki/", 1)[1]))
    return rows, names, ids


def parse_group(article: dict, requested: str, resolution: dict, species_rows: list[dict]) -> dict:
    html = article["text"]
    root = BeautifulSoup(html.get("*", "") if isinstance(html, dict) else html, "html.parser")
    root = root.select_one(".mw-parser-output") or root
    warnings = []
    if resolution.get("fragment"):
        root = section_root(root, resolution["fragment"])
    # Stub banners can be wrapped in <center> rather than marked on the root
    # child. Remove them before identifying the opening paragraphs.
    for notice in root.select(".messagebox, .metadata, .dablink, .hatnote"):
        notice.decompose()
    description = opening_description(root)
    # Notices on stub pages are not a species/group description.
    if not description:
        warnings.append("Opening description is missing on the source page.")
    image_url = main_image(root)
    membership_root = root
    if resolution.get("fragment") and article["title"] != "Family":
        membership_root = deepcopy(root)
        marker = BeautifulSoup("<h2>Members</h2>", "html.parser").h2
        membership_root.insert(0, marker)
    members = extract_members(membership_root, requested, warnings)
    if article["title"] == "Family":
        # Family sections describe the family but do not enumerate all members.
        # Reverse the already-scraped species Family fields, with clear provenance.
        family = resolution.get("fragment", requested)
        for row in species_rows:
            if any(normalize(v) == normalize(family) for k, v in row.items() if k.startswith("family_")):
                members.append({"name": row["name"], "target": row["name"],
                                "source_url": row.get("source_url", ""), "membership_type": "member",
                                "section": "Species infobox / Family", "evidence_source": "species_csv_family_field"})
        warnings.append("Family members come from the species CSV's Family fields; the group section has no complete list.")
    if article["title"] == "Ten Legendary Warriors" and requested != article["title"]:
        # The source has no dedicated opening paragraph or image for these
        # redirect-only subgroups. Do not label the parent group's prose as theirs.
        description, image_url = "", ""
        warnings.append("Redirect-only subgroup: filtered the shared warrior table; no separate opening description/main image.")
    if not image_url:
        warnings.append("No main group image found; member/gallery images were not substituted.")
    return {"group_name": requested, "name": requested, "description": description,
            "members": members, "main_image_url": image_url, "main_image_path": "",
            "image_status": "pending" if image_url else "missing", "warnings": warnings,
            "source_url": page_url(requested), "resolved_url": page_url(article["title"]) +
            ("#" + quote(resolution["fragment"].replace(" ", "_")) if resolution.get("fragment") else ""),
            "resolved_title": article["title"], "page_id": article.get("pageid"), "revision_id": article.get("revid")}


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    temporary = path.with_suffix(".csv.tmp")
    with temporary.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def export_groups(records: list[dict], resolutions: dict, species_names: set[str], species_ids: set[int],
                  category_ids: set[int], output: Path, species_csv: Path, errors: list[dict], requested: int) -> dict:
    missing, membership_rows, rows, counts = [], [], [], Counter()
    for record in records:
        row = {key: record[key] for key in ("group_name", "description", "main_image_url", "main_image_path",
                                          "image_status", "source_url", "resolved_url")}
        local = Counter()
        for member in record["members"]:
            kind = member["membership_type"]
            local[kind] += 1
            # Link targets distinguish identically displayed variants, e.g.
            # PawnChessmon (Black) and PawnChessmon (White).
            row[f"{kind}_{local[kind]}"] = member["target"] or member["name"]
            resolved = resolutions.get(member["target"], {})
            present = (normalize(member["target"] or member["name"]) in species_names or
                       normalize(resolved.get("title", "")) in species_names or
                       resolved.get("page_id") in species_ids)
            status = "matched" if present else (
                "species_missing_from_csv" if resolved.get("page_id") in category_ids else
                "unlinked_name_needs_review" if not member["target"] else
                "missing_wiki_page" if resolved.get("exists") is False else "not_in_species_category")
            candidates = []
            if not present:
                # A character page is a distinct article, but its species can
                # already be present. Report that relationship without silently
                # treating the character row as a species row.
                target = member["target"]
                base = re.sub(r"\s+\((Seekers|Liberator)\)$", "", target)
                if base != target and normalize(base) in species_names:
                    status, candidates = "character_page_species_present", [base]
                elif target.endswith(" NX") and normalize(target[:-3]) in species_names:
                    status, candidates = "game_variant_no_species_row", [target[:-3]]
                elif "(disambiguation)" in resolved.get("title", ""):
                    status = "ambiguous_species_link"
                    prefix = normalize(target) + " ("
                    candidates = sorted(n for n in species_names if n.startswith(prefix))
                elif target.endswith("/Partners"):
                    status = "partner_list_page"
                elif target and target not in resolutions:
                    status = "comparison_unresolved"
            entry = {"group_name": record["group_name"], **member, "resolved_title": resolved.get("title", ""),
                     "in_species_csv": "yes" if present else "no", "status": status,
                     "species_candidates": "; ".join(candidates),
                     "in_species_category": "yes" if resolved.get("page_id") in category_ids else "no",
                     "group_source_url": record["source_url"]}
            membership_rows.append(entry)
            if not present:
                missing.append(entry)
        for key, count in local.items():
            counts[key] = max(counts[key], count)
        rows.append(row)
    kinds = ["member", "former_member", "honorary_member"] + sorted(set(counts) - {"member", "former_member", "honorary_member"})
    columns = ["group_name", "description"] + [f"{k}_{i}" for k in kinds for i in range(1, counts[k] + 1)] + [
        "main_image_url", "main_image_path", "image_status", "source_url", "resolved_url"]
    write_csv(output / "groups.csv", columns, rows)
    detail_columns = ["group_name", "membership_type", "name", "target", "resolved_title", "in_species_csv", "status",
                      "species_candidates", "in_species_category", "section", "evidence_source", "source_url", "group_source_url"]
    write_csv(output / "members.csv", detail_columns, membership_rows)
    write_csv(output / "missing_members.csv", detail_columns, missing)
    report = {"requested_groups": requested, "exported_groups": len(records),
              "species_csv": str(species_csv.resolve()), "membership_entries": len(membership_rows),
              "unmatched_entries": len(missing), "unmatched_unique_targets": len({m["target"] or m["name"] for m in missing}),
              "unmatched_status_counts": dict(Counter(m["status"] for m in missing)),
              "downloaded_images": sum(r["image_status"] == "downloaded" for r in records),
              "groups_without_main_image": [r["group_name"] for r in records if r["image_status"] == "missing"],
              "groups_without_members": [r["group_name"] for r in records if not r["members"]],
              "groups_without_description": [r["group_name"] for r in records if not r["description"]],
              "warnings": {r["group_name"]: r["warnings"] for r in records if r["warnings"]}, "errors": errors}
    (output / "group_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "group_records.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--species-csv", type=Path, default=Path("full_output/digimon.csv"))
    parser.add_argument("--output", type=Path, default=Path("groups_output"))
    parser.add_argument("--limit", type=int, help="Only the first N group entries (default: all).")
    parser.add_argument("--offline", action="store_true", help="Reuse cached API responses and images only.")
    parser.add_argument("--incremental", action="store_true")
    parser.add_argument("--delay", type=float, default=1.5)
    args = parser.parse_args()
    if not args.species_csv.exists():
        parser.error("Species CSV not found. Supply --species-csv with your existing dataset.")
    if args.delay < 0 or args.limit is not None and args.limit < 1:
        parser.error("Delay must be nonnegative and limit must be positive.")
    species_rows, species_names, species_ids = load_species(args.species_csv)
    category_path = args.species_csv.parent / "cache/category.json"
    category = json.loads(category_path.read_text(encoding="utf-8")) if category_path.exists() else []
    category_ids = {p["pageid"] for p in category}
    if not category:
        parser.error("The species category cache is required beside the CSV at cache/category.json.")
    client = GroupClient(args.output, args.delay, args.offline, args.incremental)
    if args.incremental:
        # Redirects/membership resolution are inexpensive batched metadata, not article downloads.
        (client.cache / "resolved_titles.json").unlink(missing_ok=True)
    records, errors, resolved = [], [], {}
    requested = 0
    try:
        pages = [p for p in client.group_pages() if p["ns"] == 0]
        pages = pages[:args.limit] if args.limit else pages
        requested = len(pages)
        if args.incremental:
            check_pages(client, [p["title"] for p in pages])
        resolved_groups = client.resolve([p["title"] for p in pages])
        for index, page in enumerate(pages, 1):
            title = page["title"]
            print(f"[{index}/{requested}] {title}", flush=True)
            try:
                article = client.article(title)
                record = parse_group(article, title, resolved_groups[title], species_rows)
                if record["main_image_url"]:
                    try:
                        client.download_image(record)
                    except (requests.RequestException, ValueError, RuntimeError, OSError) as exc:
                        record["image_status"] = "failed"
                        errors.append({"group": title, "stage": "image", "error": str(exc)})
                records.append(record)
            except (requests.RequestException, ValueError, KeyError, RuntimeError, OSError) as exc:
                errors.append({"group": title, "stage": "article", "error": str(exc)})
        print("Resolving member aliases and comparing with species CSV...", flush=True)
        targets = list(dict.fromkeys(m["target"] for r in records for m in r["members"] if m["target"]))
        resolved = client.resolve(targets)
    except KeyboardInterrupt:
        errors.append({"stage": "run", "error": "Interrupted; rerun the same command to reuse the cache."})
    except (requests.RequestException, ValueError, KeyError, RuntimeError, OSError) as exc:
        errors.append({"stage": "discovery_or_comparison", "error": str(exc)})
    finally:
        # If interrupted during alias resolution, still use resolutions already
        # cached. The report records the interrupted comparison explicitly.
        cache = client.cache / "resolved_titles.json"
        if cache.exists():
            resolved.update(json.loads(cache.read_text(encoding="utf-8")))
        report = export_groups(records, resolved, species_names, species_ids, category_ids,
                               args.output, args.species_csv, errors, requested)
        client.session.close()
        if args.incremental:
            save_stats(client)
    print(f"Saved {len(records)} groups and {report['downloaded_images']} images to {args.output}.")
    print(f"Unmatched membership entries: {report['unmatched_entries']}; see missing_members.csv.")
    print(f"Errors: {len(errors)}; see group_report.json.")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
