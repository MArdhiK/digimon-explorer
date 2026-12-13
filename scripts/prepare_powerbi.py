"""Build normalized CSV tables and an offline audit from saved scraper exports.

No network requests, fuzzy species matching, or changes to scraper outputs.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote, urlparse

from bs4 import BeautifulSoup, SoupStrainer
from scripts.data_quality import corrections, version_changes, commit_history, sample_validation


def clean(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(value or ""))).strip()


def key(value):
    return clean(value).replace("_", " ")


def stable_id(prefix, *values):
    payload = json.dumps(values, ensure_ascii=False, separators=(",", ":"))
    return prefix + hashlib.sha256(payload.encode()).hexdigest()[:20]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_csv(path, columns, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def cache_fingerprint(directory):
    digest = hashlib.sha256()
    for path in sorted(directory.glob("*.json")):
        digest.update(path.name.encode())
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def cache_evidence_path(path):
    """Stable source-folder/cache/file reference across temporary runner folders."""
    return (Path(path.parent.parent.name) / path.parent.name / path.name).as_posix()


class Resolver:
    """Exact names/URLs plus saved, unambiguous MediaWiki redirect evidence."""
    def __init__(self, records, cache_dir):
        candidates = defaultdict(set)
        self.evidence = {}
        for row in records:
            did = "D" + str(row["page_id"])
            for value in (row["name"], unquote(urlparse(row["source_url"]).path.split("/wiki/")[-1])):
                candidates[key(value)].add(did)
        self.exact = {k: next(iter(v)) for k, v in candidates.items() if len(v) == 1}
        self.redirects = {}
        saved_titles = cache_dir / "resolved_titles.json"
        known_ids = {"D" + str(r["page_id"]) for r in records}
        if saved_titles.exists():
            for alias, info in read_json(saved_titles).items():
                did = "D" + str(info.get("page_id"))
                if info.get("exists") and not info.get("fragment") and did in known_ids:
                    candidates[key(alias)].add(did)
                    self.evidence[key(alias)] = cache_evidence_path(saved_titles)
        for path in sorted(cache_dir.glob("*.json")):
            data = read_json(path)
            batches = data if isinstance(data, list) else [data]
            for batch in batches:
                if not isinstance(batch, dict):
                    continue
                query = batch.get("query", {})
                for redirect in query.get("redirects", []) + query.get("normalized", []):
                    if not redirect.get("tofragment"):
                        candidates[key(redirect["from"])].update(
                            [self.exact[key(redirect["to"])]] if key(redirect["to"]) in self.exact else []
                        )
                        self.evidence[key(redirect["from"])] = cache_evidence_path(path)
        self.redirects = {k: next(iter(v)) for k, v in candidates.items() if len(v) == 1 and k not in self.exact}

    def resolve(self, value):
        return self.exact.get(key(value), self.redirects.get(key(value), ""))

    def enrich(self, records, cache_dir):
        """Collect romanized title names and explicit link labels, rejecting collisions."""
        proposals = defaultdict(set)
        evidence = []
        known = {"D" + str(r["page_id"]): r for r in records}
        for path in sorted(cache_dir.glob("*.json")):
            data = read_json(path)
            did = "D" + str(data.get("pageid")) if isinstance(data, dict) else ""
            if did not in known or not isinstance(data.get("text"), dict):
                continue
            soup = BeautifulSoup(data["text"].get("*", ""), "html.parser", parse_only=SoupStrainer("aside"))
            title = soup.select_one('[data-source="name"]')
            entries = []
            if title:
                for node in title.select('[lang="ja-Latn-hepburn"], .t_nihongo_romaji'):
                    entries.append((clean(node.get_text(" ", strip=True)), did, "romanized_infobox_name"))
            for node in soup.select('.pi-data-value a[href^="/wiki/"]'):
                parsed = urlparse(node["href"])
                if parsed.fragment or parsed.query:
                    continue
                target = self.resolve(unquote(parsed.path.removeprefix("/wiki/")))
                label = clean(node.get_text(" ", strip=True))
                if target and label:
                    entries.append((label, target, "explicit_infobox_link_label"))
            for alias, target, kind in entries:
                if not alias or alias == known[target]["name"]:
                    continue
                proposals[key(alias)].add(target)
                evidence.append(dict(alias=alias, digimon_id=target, evidence_kind=kind,
                                     source_url=known[did]["source_url"], revision_id=data.get("revid", ""),
                                     evidence_file=cache_evidence_path(path)))
        self.alias_evidence = []
        self.alias_conflicts = []
        for row in evidence:
            alias = key(row["alias"])
            candidates = proposals[alias] | ({self.resolve(alias)} if self.resolve(alias) else set())
            if len(candidates) != 1:
                self.alias_conflicts.append(row)
                continue
            self.alias_evidence.append(row)
            if alias not in self.exact:
                self.redirects[alias] = row["digimon_id"]
                self.evidence[alias] = row["evidence_file"]


def evolution_paths(edges, dimensions, stages=6, limit=250000):
    """All-start simple paths, bounded in length, with no repeated species per row."""
    if not 2 <= stages <= 10:
        raise ValueError("Path stages must be between 2 and 10")
    by_id = {r["digimon_id"]: r for r in dimensions}
    children = defaultdict(set)
    for a, b in edges:
        children[a].add(b)
    result, cycle_edges = [], set()

    def visit(path):
        last = path[-1]
        blocked = children[last].intersection(path)
        cycle_edges.update((last, target) for target in blocked)
        available = sorted(children[last].difference(path))
        if len(path) < stages and available:
            for target in available:
                visit(path + [target])
            return
        if len(result) >= limit:
            raise ValueError(f"Path limit {limit} exceeded; reduce --path-stages or raise --path-limit")
        reason = "depth_limit" if len(path) == stages and available else "cycle_blocked" if blocked else "leaf"
        row = dict(path_id=stable_id("P", path), node_count=len(path), termination_reason=reason,
                   context="species_infobox_unspecified")
        for index in range(1, stages + 1):
            did = path[index - 1] if index <= len(path) else ""
            row[f"stage_{index}_id"] = did
            row[f"stage_{index}_name"] = by_id[did]["name"] if did else ""
            row[f"stage_{index}_image_url"] = by_id[did]["image_url"] if did else ""
        result.append(row)

    for did in sorted(by_id):
        visit([did])
    return result, cycle_edges


def build(root, output, path_stages=6, path_limit=250000):
    records = read_json(root / "full_output/records.json")
    groups = read_json(root / "groups_output/group_records.json")
    charts = read_json(root / "digifuse_output/recipes.json")
    correction_file = root / "data_corrections.csv"
    records, excluded, applied = corrections(records, correction_file)
    resolver = Resolver(records, root / "groups_output/cache")
    resolver.enrich(records, root / "full_output/cache")
    tables, issues = {}, []

    def issue(kind, owner, field, value, source):
        issues.append(dict(issue_type=kind, owner=owner, field=field, raw_value=value, source_url=source))

    def table(name, columns, rows):
        unique = {json.dumps(r, sort_keys=True, ensure_ascii=False): r for r in rows}
        rows = sorted(unique.values(), key=lambda r: json.dumps(r, sort_keys=True, ensure_ascii=False))
        tables[name] = (columns.split(), rows)

    ids = ["D" + str(r["page_id"]) for r in records]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate page IDs in species source; resolve before building")
    dimensions, properties, attacks, relationships, evolution, variations = [], [], [], [], [], []
    conditional = []
    recipe_rows, ingredients, pairs = [], [], []

    def add_recipe(participants, result_id, result_name, source, source_kind,
                   raw, status, notes="", source_row="", revision="", references="", source_recipe_id=""):
        rid = stable_id("F", source_kind, source, raw, result_name, source_row)
        recipe_rows.append(dict(recipe_id=rid, result_id=result_id, result_name=result_name,
                                ingredient_count=len(participants), status=status, source_kind=source_kind,
                                raw_text=raw, notes=notes, source_url=source, source_row=source_row,
                                revision_id=revision, references=references, source_recipe_id=source_recipe_id))
        for index, (name, did) in enumerate(participants, 1):
            ingredients.append(dict(recipe_id=rid, ingredient_position=index, digimon_id=did,
                                    ingredient_name=name, match_status="matched" if did else "unresolved"))
        if status == "matched" and len(participants) == 2 and all(d for _, d in participants):
            for first, second in set(((participants[0][1], participants[1][1]), (participants[1][1], participants[0][1]))):
                pairs.append(dict(first_id=first, second_id=second, result_id=result_id, recipe_id=rid))

    relation_fields = {"prior_forms", "next_forms", "variation", "lateral_forms",
                       "lateral_prior_forms", "lateral_next_forms", "digifuse_forms", "slide_forms"}
    for record in records:
        did, name, source = "D" + str(record["page_id"]), record["name"], record["source_url"]
        image = root / "full_output" / record.get("main_image_path", "")
        exists = bool(record.get("main_image_path")) and image.is_file()
        dimensions.append(dict(digimon_id=did, name=name, description=clean(record.get("description")),
                               image_url=record.get("main_image_url", ""),
                               image_path=(Path("full_output") / record["main_image_path"]).as_posix() if record.get("main_image_path") else "",
                               image_exists=str(exists).lower(), source_url=source,
                               revision_id=record.get("revision_id", "")))
        if not exists:
            issue("missing_local_image", name, "image", record.get("main_image_path", ""), source)
        if not clean(record.get("description")):
            issue("missing_description", name, "description", "", source)
        for warning in record.get("warnings", []):
            issue("source_warning", name, "warnings", warning, source)
        for position, attack in enumerate(record.get("attacks", []), 1):
            attacks.append(dict(digimon_id=did, position=position, name=clean(attack["name"]),
                                description=clean(attack.get("description")), source_url=source))
        for field, values in record["fields"].items():
            for value in values:
                value = clean(value)
                if (did, field, value) in excluded:
                    relationships.append(dict(digimon_id=did, relation_type=field, target_id="", raw_value=value,
                                              match_status="excluded_by_correction", source_url=source))
                    continue
                if field not in relation_fields and field != "groups":
                    properties.append(dict(digimon_id=did, property_type=field, value=value, source_url=source))
                if field not in relation_fields:
                    continue
                target = resolver.resolve(value)
                relationships.append(dict(digimon_id=did, relation_type=field, target_id=target,
                                          raw_value=value, match_status="matched" if target else "needs_review", source_url=source))
                if field == "variation" and target:
                    variations.append(dict(digimon_id=did, variation_id=target, source_url=source))
                if field in {"prior_forms", "next_forms"} and target:
                    before, after = (target, did) if field == "prior_forms" else (did, target)
                    evolution.append(dict(from_id=before, to_id=after, evidence_field=field, source_url=source,
                                          context="species_infobox_unspecified", raw_value=value))
                # Only explicit plus-separated, exactly resolved participants become infobox recipes.
                # Conditions such as '(w/ ...)', items and humans remain in review.
                if field == "prior_forms" and not target and " + " in value:
                    parts = value.split(" + ")
                    participants = [(p, resolver.resolve(p)) for p in parts]
                    if all(d for _, d in participants):
                        add_recipe(participants, did, name, source, "infobox_prior_forms", value,
                                   "matched", revision=record.get("revision_id", ""))
                        relationships[-1]["match_status"] = "fusion_recipe_matched"
                        continue
                if not target:
                    condition = re.fullmatch(r"(.+?)\s*(\(w/.*)", value)
                    conditional_target = resolver.resolve(condition[1]) if condition else ""
                    category = "conditional_requirement" if condition else "compound_participants" if " + " in value else "non_species_reference" if re.search(r"\bcharts?\b", value, re.I) else "unresolved_name"
                    relationships[-1]["match_status"] = category
                    if conditional_target and field in {"prior_forms", "next_forms"}:
                        before, after = (conditional_target, did) if field == "prior_forms" else (did, conditional_target)
                        conditional.append(dict(from_id=before, to_id=after, requirements=condition[2],
                                                raw_value=value, source_url=source, status="requirements_not_resolved"))
                    issue("relationship_" + category, name, field, value, source)

    group_rows, memberships = [], []
    group_ids = {}
    for group in groups:
        gid = stable_id("G", group["group_name"])
        group_ids[key(group["group_name"])] = gid
        group_rows.append(dict(group_id=gid, name=group["group_name"], description=clean(group.get("description")),
                               image_url=group.get("main_image_url", ""), source_url=group["source_url"], detail_status="group_article"))
    with (root / "groups_output/members.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            did = resolver.resolve(row["resolved_title"] or row["target"])
            # Do not turn a suggested species counterpart of a character/human into a match.
            if row["status"] != "matched" or not did:
                issue("group_member_" + (row["status"] if row["status"] != "matched" else "resolution_not_reproduced"), row["group_name"], row["membership_type"], row["name"], row["group_source_url"])
                continue
            memberships.append(dict(group_id=group_ids[key(row["group_name"])], digimon_id=did,
                                    membership_type=row["membership_type"], evidence_source=row["evidence_source"],
                                    section=row["section"], source_url=row["group_source_url"]))
    for record in records:
        for group in record["fields"].get("groups", []):
            gid = group_ids.get(key(group))
            if gid:
                memberships.append(dict(group_id=gid, digimon_id="D" + str(record["page_id"]),
                                        membership_type="member", evidence_source="species_infobox",
                                        section="Groups", source_url=record["source_url"]))
            else:
                issue("group_not_in_group_dataset", record["name"], "groups", group, record["source_url"])
                gid = stable_id("G", group)
                group_ids[key(group)] = gid
                group_rows.append(dict(group_id=gid, name=group, description="", image_url="",
                                       source_url=record["source_url"], detail_status="species_infobox_only"))
                memberships.append(dict(group_id=gid, digimon_id="D" + str(record["page_id"]),
                                        membership_type="member", evidence_source="species_infobox",
                                        section="Groups", source_url=record["source_url"]))

    for chart in charts:
        participants = [(p["name"], resolver.resolve(p.get("target") or p["name"]))
                        for p in [chart["base"]] + chart["additional"]]
        result = chart["result"]
        result_id = resolver.resolve(result.get("target") or result["name"])
        raw = " | ".join(chart.get(k, "") for k in ("base_text", "additional_text", "result_text"))
        notes = chart.get("notes", "")
        status = "matched"
        if not result_id or not all(d for _, d in participants):
            status = "unresolved_participant_or_result"
        if len(participants) < 2 or re.search(r"\bmultiple\b|\?|\bcompiled differently\b", raw + " " + notes, re.I):
            status = "requirements_need_review"
        if status != "matched":
            issue("fusion_" + status, result["name"], "recipe", raw, chart["source_url"])
        add_recipe(participants, result_id, result["name"], chart["source_url"], "digifuse_chart", raw,
                   status, notes, chart.get("source_row", ""), chart.get("revision_id", ""),
                   json.dumps(chart.get("references", []), ensure_ascii=False), chart.get("recipe_id", ""))

    table("Digimon", "digimon_id name description image_url image_path image_exists source_url revision_id", dimensions)
    table("DigimonProperty", "digimon_id property_type value source_url", properties)
    table("DigimonAttack", "digimon_id position name description source_url", attacks)
    table("Group", "group_id name description image_url source_url detail_status", group_rows)
    table("DigimonGroup", "group_id digimon_id membership_type evidence_source section source_url", memberships)
    table("DigimonVariation", "digimon_id variation_id source_url", variations)
    # Evidence can repeat an edge; expose each directed edge once for filtering.
    by_id = {r["digimon_id"]: r for r in dimensions}
    edges = defaultdict(list)
    for row in evolution:
        edges[row["from_id"], row["to_id"]].append(row)
    table("Digivolution", "from_id from_name to_id to_name to_image_url evidence_count context source_urls", [
        dict(from_id=a, from_name=by_id[a]["name"], to_id=b, to_name=by_id[b]["name"],
             to_image_url=by_id[b]["image_url"], evidence_count=len(rows), context="species_infobox_unspecified",
             source_urls=json.dumps(sorted({r["source_url"] for r in rows}))) for (a, b), rows in edges.items()])
    table("RelationshipEvidence", "digimon_id relation_type target_id raw_value match_status source_url", relationships)
    table("ConditionalEvolution", "from_id to_id requirements raw_value source_url status", conditional)
    table("FusionRecipe", "recipe_id result_id result_name ingredient_count status source_kind raw_text notes source_url source_row revision_id references source_recipe_id", recipe_rows)
    table("FusionIngredient", "recipe_id ingredient_position digimon_id ingredient_name match_status", ingredients)
    table("FusionPairEvidence", "first_id second_id result_id recipe_id", pairs)
    table("FusionPair", "first_id first_name second_id second_name result_id result_name result_image_url", [
        dict(first_id=a, first_name=by_id[a]["name"], second_id=b, second_name=by_id[b]["name"],
             result_id=c, result_name=by_id[c]["name"], result_image_url=by_id[c]["image_url"])
        for a, b, c in sorted({(r["first_id"], r["second_id"], r["result_id"]) for r in pairs})])
    for row in resolver.alias_conflicts:
        issue("ambiguous_alias", row["digimon_id"], "alias", row["alias"], row["source_url"])
    table("ReviewIssues", "issue_type owner field raw_value source_url", issues)
    table("Alias", "alias digimon_id evidence_file", [dict(alias=k, digimon_id=v, evidence_file=resolver.evidence[k]) for k, v in resolver.redirects.items()])
    table("AliasEvidence", "alias digimon_id evidence_kind source_url revision_id evidence_file", resolver.alias_evidence)
    search = [dict(search_name=r["name"], digimon_id=r["digimon_id"], canonical_name=r["name"], name_kind="canonical") for r in dimensions]
    search.extend(dict(search_name=alias, digimon_id=did, canonical_name=by_id[did]["name"], name_kind="alias") for alias, did in resolver.redirects.items())
    table("DigimonSearch", "search_name digimon_id canonical_name name_kind", search)
    conditional_pairs = {(r["from_id"], r["to_id"]) for r in conditional}
    context_review_pairs = set(edges) & conditional_pairs
    paths, cycle_edges = evolution_paths(edges, dimensions, path_stages, path_limit)
    for path in paths:
        nodes = [path[f"stage_{i}_id"] for i in range(1, path_stages + 1) if path[f"stage_{i}_id"]]
        path["context_review_count"] = sum((a, b) in context_review_pairs for a, b in zip(nodes, nodes[1:]))
        path["context_status"] = "mixed_condition_evidence" if path["context_review_count"] else "media_context_unspecified"
    path_columns = "path_id node_count termination_reason context context_review_count context_status " + " ".join(f"stage_{i}_id stage_{i}_name stage_{i}_image_url" for i in range(1, path_stages + 1))
    table("EvolutionPath", path_columns, paths)
    table("EvolutionCycleEdge", "from_id to_id", [dict(from_id=a, to_id=b) for a, b in cycle_edges])
    table("AppliedCorrection", "correction_id status digimon_id expected_revision_id field action old_value new_value reason evidence_url", applied)
    table("EvolutionContextReview", "from_id from_name to_id to_name reason", [
        dict(from_id=a, from_name=by_id[a]["name"], to_id=b, to_name=by_id[b]["name"],
             reason="ordinary_and_conditional_evidence_exist_across_sources") for a, b in sorted(context_review_pairs)])
    table("ReverseEvolution", "selected_id selected_name predecessor_id predecessor_name predecessor_image_url source_urls", [
        dict(selected_id=r["to_id"], selected_name=r["to_name"], predecessor_id=r["from_id"],
             predecessor_name=r["from_name"], predecessor_image_url=by_id[r["from_id"]]["image_url"], source_urls=r["source_urls"])
        for r in tables["Digivolution"][1]])
    reverse_fusion = []
    for recipe in tables["FusionRecipe"][1]:
        if recipe["status"] != "matched":
            continue
        for ingredient in ingredients:
            if ingredient["recipe_id"] == recipe["recipe_id"]:
                did = ingredient["digimon_id"]
                reverse_fusion.append(dict(selected_id=recipe["result_id"], selected_name=recipe["result_name"],
                                          recipe_id=recipe["recipe_id"], ingredient_position=ingredient["ingredient_position"],
                                          digimon_id=did, ingredient_name=by_id[did]["name"],
                                          ingredient_image_url=by_id[did]["image_url"], source_url=recipe["source_url"]))
    table("ReverseFusion", "selected_id selected_name recipe_id ingredient_position digimon_id ingredient_name ingredient_image_url source_url", reverse_fusion)
    table("SampleValidation", "owner target expected_kind status source_url revision_id source_excerpt", sample_validation(root, tables))
    asset_manifest = root / "powerbi_assets/manifest.csv"
    asset_columns = "entity_type digimon_id group_id name source_path source_format source_sha256 png_path png_sha256 width height image_url status error"
    asset_rows = []
    if asset_manifest.exists():
        with asset_manifest.open(encoding="utf-8-sig", newline="") as stream:
            asset_rows = list(csv.DictReader(stream))
    table("ImageAsset", asset_columns, asset_rows)
    current_snapshot, delta, previous_snapshot = version_changes(output, tables)
    table("DatasetChanges", "table_name entity_key change_type before_json after_json", delta["changes"])

    known_ids = set(ids)
    known_groups = {r["group_id"] for r in group_rows}
    known_recipes = {r["recipe_id"] for r in recipe_rows}
    if len(known_recipes) != len(recipe_rows):
        raise ValueError("Recipe ID collision")
    for name, (_, rows) in tables.items():
        for row in rows:
            for column, value in row.items():
                domain = known_ids if column in {"digimon_id", "variation_id", "target_id", "from_id", "to_id", "first_id", "second_id", "result_id", "selected_id", "predecessor_id"} or re.fullmatch(r"stage_\d+_id", column) else known_groups if column == "group_id" else known_recipes if column == "recipe_id" else None
                if domain is not None and value and value not in domain:
                    raise ValueError(f"Broken reference: {name}.{column}={value}")
    output.mkdir(parents=True, exist_ok=True)
    for name, (columns, rows) in tables.items():
        write_csv(output / (name + ".csv"), columns, rows)
    commit_history(output, current_snapshot, delta, previous_snapshot)
    inputs = ["full_output/records.json", "groups_output/group_records.json", "groups_output/members.csv", "digifuse_output/recipes.json"]
    report = dict(input_rows=dict(species=len(records), groups=len(groups), digifuse_recipes=len(charts)),
                  output_rows={name: len(rows) for name, (_, rows) in tables.items()},
                  issue_counts=dict(sorted(Counter(r["issue_type"] for r in tables["ReviewIssues"][1]).items())),
                  fusion_status_counts=dict(Counter(r["status"] for r in recipe_rows)),
                  unique_evolution_edges=len({(r["from_id"], r["to_id"]) for r in evolution}),
                  unique_fusion_pairs=len({(r["first_id"], r["second_id"], r["result_id"]) for r in pairs}),
                  paths=dict(maximum_nodes=path_stages, maximum_rows=path_limit, termination_counts=dict(Counter(p["termination_reason"] for p in paths)), cycle_edges_blocked=len(cycle_edges)),
                  validation=dict(unique_species_ids=True, unique_recipe_ids=True, foreign_keys_valid=True),
                  source_reports={p: read_json(root / p).get("errors", []) for p in ["full_output/field_report.json", "groups_output/group_report.json", "digifuse_output/report.json"]},
                  input_sha256={p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in inputs})
    report["cache_sha256"] = {p: cache_fingerprint(root / p) for p in ("full_output/cache", "groups_output/cache")}
    report["dataset_version"] = {k: v for k, v in delta.items() if k != "changes"}
    report["dataset_version"]["change_count"] = len(delta["changes"])
    report["sample_validation"] = dict(Counter(r["status"] for r in tables["SampleValidation"][1]))
    report["paths"]["paths_with_mixed_condition_evidence"] = sum(bool(r["context_review_count"]) for r in paths)
    report["image_assets"] = dict(Counter(r["status"] for r in asset_rows))
    if correction_file.exists():
        report["input_sha256"]["data_corrections.csv"] = hashlib.sha256(correction_file.read_bytes()).hexdigest()
    if asset_manifest.exists():
        report["input_sha256"]["powerbi_assets/manifest.csv"] = hashlib.sha256(asset_manifest.read_bytes()).hexdigest()
    (output / "audit_report.json").write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, default=Path("powerbi_data"))
    parser.add_argument("--path-stages", type=int, default=6)
    parser.add_argument("--path-limit", type=int, default=250000)
    args = parser.parse_args()
    print(json.dumps(build(args.root.resolve(), args.output.resolve(), args.path_stages, args.path_limit), ensure_ascii=False, indent=2))
