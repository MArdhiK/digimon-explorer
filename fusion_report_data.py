"""Group equivalent fusion evidence without losing multiplicity or source details."""
import hashlib
import json
from collections import Counter, defaultdict


RECOVERED_LABEL_NOTE = "Base/additional labels recovered from shared image cells and the following explicit labels in the same columns."


def canonical_recipes(recipes, ingredients, profile_names):
    by_recipe = defaultdict(list)
    for item in ingredients:
        by_recipe[item["recipe_id"]].append(item)
    groups = {}
    for recipe in recipes:
        if recipe["status"] != "matched":
            continue
        parts = by_recipe[recipe["recipe_id"]]
        if not recipe["result_id"] or not parts or any(not p["digimon_id"] for p in parts):
            raise ValueError("A matched recipe has unresolved participants")
        amounts = Counter(p["digimon_id"] for p in parts)
        notes = recipe.get("notes", "").strip()
        requirements = recipe.get("requirements", "").strip()
        if notes and notes != RECOVERED_LABEL_NOTE:
            requirements = " | ".join(filter(None, [requirements, notes]))
        context = recipe.get("context", "").strip() or "Media context not specified"
        signature = (recipe["result_id"], tuple(sorted(amounts.items())), requirements, context)
        if signature not in groups:
            payload = json.dumps(signature, ensure_ascii=False, separators=(",", ":"))
            groups[signature] = dict(id="R" + hashlib.sha256(payload.encode()).hexdigest()[:20],
                                     result_id=recipe["result_id"], amounts=amounts, requirements=requirements,
                                     context=context, evidence=[])
        groups[signature]["evidence"].append(recipe)

    by_result = defaultdict(list)
    for group in groups.values():
        ordered = sorted(group["amounts"].items(), key=lambda p: (profile_names[p[0]].casefold(), p[0]))
        group["ordered"] = ordered
        group["formula"] = " + ".join((f"{qty} x " if qty > 1 else "") + profile_names[did] for did, qty in ordered)
        by_result[group["result_id"]].append(group)

    catalog, ingredient_rows, source_rows = [], [], []
    for result_id in sorted(by_result):
        variants = sorted(by_result[result_id], key=lambda g: (sum(g["amounts"].values()), g["formula"], g["requirements"], g["context"]))
        for number, group in enumerate(variants, 1):
            count = sum(group["amounts"].values())
            label = f"Recipe {number} | {count} ingredients"
            source_urls = {r["source_url"] for r in group["evidence"]}
            catalog.append({"Recipe ID": group["id"], "Result ID": result_id, "Result": profile_names[result_id],
                            "Recipe": label, "Ingredient Count": str(count), "Source Count": str(len(source_urls)),
                            "Evidence Count": str(len(group["evidence"])), "Formula": group["formula"],
                            "Requirements": group["requirements"] or "No additional requirement recorded",
                            "Context": group["context"]})
            for position, (did, qty) in enumerate(group["ordered"], 1):
                ingredient_rows.append({"Recipe ID": group["id"], "Recipe": label, "Position": str(position),
                                        "Digimon ID": did, "Ingredient": profile_names[did], "Quantity": str(qty)})
            for evidence in sorted(group["evidence"], key=lambda r: r["recipe_id"]):
                source_rows.append({"Recipe ID": group["id"], "Source Record": evidence["recipe_id"],
                                    "Source Type": "Species infobox" if evidence["source_kind"] == "infobox_prior_forms" else "DigiFuse chart",
                                    "Source": evidence["source_url"], "Source Row": evidence.get("source_row", ""),
                                    "Original Text": evidence["raw_text"], "Notes": evidence.get("notes", "")})
    return catalog, ingredient_rows, source_rows
