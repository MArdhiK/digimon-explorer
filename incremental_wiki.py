"""Check small MediaWiki metadata batches before reusing saved article HTML."""
import hashlib
import json


def article_path(client, title):
    return client.cache / (hashlib.sha256(title.encode("utf-8")).hexdigest()[:20] + ".json")


def check_pages(client, titles):
    titles = list(dict.fromkeys(t for t in titles if t not in client.checked_pages))
    if not titles:
        return
    state_path = client.cache / "remote_versions.json"
    versions = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    for start in range(0, len(titles), 40):
        batch = titles[start:start + 40]
        print(f"Checking revisions: {start + 1}-{start + len(batch)} of {len(titles)}", flush=True)
        data = client.api(action="query", titles="|".join(batch), redirects=1, prop="info")["query"]
        client.incremental_stats["metadata_requests"] += 1
        aliases = {r["from"]: r["to"] for r in data.get("normalized", []) + data.get("redirects", [])}
        pages = {p["title"]: p for p in data["pages"].values()}
        for title in batch:
            canonical, visited = title, set()
            while canonical in aliases and canonical not in visited:
                visited.add(canonical)
                canonical = aliases[canonical]
            page = pages.get(canonical)
            if not page or "missing" in page or "invalid" in page or not page.get("lastrevid"):
                raise ValueError("Unable to check current article version: " + title)
            current = {"page_id": page["pageid"], "revision_id": page["lastrevid"],
                       "touched": page.get("touched"), "title": canonical}
            path = article_path(client, title)
            saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
            previous = versions.get(title)
            unchanged = bool(saved and saved.get("pageid") == current["page_id"]
                             and saved.get("revid") == current["revision_id"]
                             and saved.get("title") == current["title"])
            # 'touched' also notices invalidation caused by transcluded templates.
            if previous and previous.get("touched") != current["touched"]:
                unchanged = False
            if not unchanged:
                if path.exists():
                    path.unlink()
                client.incremental_stats["new_or_changed"].append(title)
            else:
                client.incremental_stats["unchanged"] += 1
            versions[title] = current
            client.checked_pages.add(title)
    state_path.write_text(json.dumps(versions, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def save_stats(client):
    (client.output / "incremental_report.json").write_text(
        json.dumps(client.incremental_stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
