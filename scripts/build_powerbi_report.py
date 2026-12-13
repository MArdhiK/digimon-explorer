"""Build the Digimon Explorer PBIP report and local image thumbnails.

Run with the Python environment containing Pillow. No cloud deployment.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import sys
from copy import deepcopy
from collections import defaultdict
from pathlib import Path

from PIL import Image
from scripts.fusion_report_data import canonical_recipes
from scripts.cached_relationship_evidence import CachedEvidence, related_forms, enrich_recipes

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "powerbi_report"
SCHEMA = "https://developer.microsoft.com/json-schemas/"
NAVY, PANEL, CYAN, WHITE, MUTED = "#0B1424", "#142238", "#31D6E5", "#EDF4FC", "#B6C6D8"


def read(name):
    with (ROOT / "powerbi_data" / (name + ".csv")).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def save_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_data(name, rows, columns=None):
    columns = columns or list(rows[0])
    path = OUT / "data" / (name + ".csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    return columns


def literal(value):
    value = "true" if value is True else "false" if value is False else str(value) + "D" if isinstance(value, (int, float)) else "'" + value.replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": value}}}


def color(value):
    return {"solid": {"color": literal(value)}}


def obj(**properties):
    return [{"properties": properties}]


def field(table, column):
    return {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": column}}


def selected(table, column, value):
    return {"filter": {"Version": 2, "From": [{"Name": "d", "Entity": table, "Type": 0}],
                       "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": column}}],
                                                         "Values": [[{"Literal": {"Value": "'" + value.replace("'", "''") + "'"}}]]}}}]}}


def visual(name, kind, x, y, w, h, title="", table=None, columns=(), extra=None):
    config = {"visualType": kind, "drillFilterOtherVisuals": True,
              "visualContainerObjects": {
                  "title": obj(show=literal(bool(title)), text=literal(title), fontColor=color(WHITE), fontSize=literal(15), bold=literal(True)),
                  "background": obj(show=literal(True), color=color(PANEL), transparency=literal(0)),
                  "border": obj(show=literal(True), color=color("#28465C"), radius=literal(10)),
                  "visualHeader": obj(show=literal(False))}}
    if table:
        config["query"] = {"queryState": {"Values": {"projections": [
            {"field": field(table, column), "queryRef": table + "." + column, "nativeQueryRef": column,
             "displayName": column, "active": True} for column in columns]}}}
    if kind == "tableEx":
        config["objects"] = {
            "grid": obj(gridVertical=literal(False), gridHorizontal=literal(False), rowPadding=literal(8), imageHeight=literal(130)),
            "columnHeaders": obj(fontColor=color(CYAN), backColor=color(PANEL), fontSize=literal(12), wordWrap=literal(True)),
            "values": obj(fontColorPrimary=color(WHITE), backColorPrimary=color(PANEL), fontColorSecondary=color(WHITE), backColorSecondary=color(PANEL), fontSize=literal(13), wordWrap=literal(True)),
            "total": obj(totals=literal(False))}
        if table in {"RelatedForms", "LateralForms", "FusionEvidence", "RecipeSources"}:
            config["objects"]["grid"][0]["properties"]["rowPadding"] = literal(4)
            config["objects"]["values"][0]["properties"].update(wordWrap=literal(False), fontSize=literal(12))
        if name == "overview_group_description":
            config["objects"]["values"][0]["properties"]["fontSize"] = literal(11)
    if extra:
        for key, value in extra.items():
            if isinstance(value, dict) and key in config:
                config[key].update(value)
            else:
                config[key] = value
    return {"$schema": SCHEMA + "fabric/item/report/definition/visualContainer/2.9.0/schema.json", "name": name,
            "position": dict(x=x, y=y, width=w, height=h, z=y * 10 + x, tabOrder=y * 10 + x), "visual": config}


def text(name, message, x, y, w, h, size=12, shade=MUTED):
    v = visual(name, "textbox", x, y, w, h)
    v["visual"]["objects"] = {"general": obj(paragraphs=[{"textRuns": [{"value": message, "textStyle": {"fontFamily": "Segoe UI", "fontSize": str(size) + "pt", "color": shade}}]}])}
    v["visual"]["visualContainerObjects"] = {"background": obj(show=literal(False)), "border": obj(show=literal(False))}
    return v


def slicer(name, table, column, x, y, w, title, default=None, sync=False):
    objects = {"data": obj(mode=literal("Dropdown")), "selection": obj(singleSelect=literal(True), selectAllCheckboxEnabled=literal(False)),
               "items": obj(fontColor=color(WHITE), background=color(PANEL), textSize=literal(13)),
               "header": obj(show=literal(False)),
               "general": obj(selfFilterEnabled=literal(True))}
    if default:
        objects["general"][0]["properties"]["filter"] = selected(table, column, default)
    extra = {"objects": objects}
    if sync:
        extra["syncGroup"] = {"groupName": "SelectedDigimon" if sync is True else sync, "fieldChanges": False, "filterChanges": True}
    return visual(name, "slicer", x, y, w, 92, title, table, [column], extra)


def gallery(name, x, y, w, h, title):
    v = visual(name, "advancedSlicerVisual", x, y, w, h, title, "Profiles", ["Name"])
    v["visual"]["objects"] = deepcopy(json.loads((ROOT / "scripts/templates/powerbi_gallery_template.json").read_text(encoding="utf-8")))
    v["visual"]["objects"]["selection"] = obj(singleSelect=literal(True))
    v["visual"]["syncGroup"] = {"groupName": "SelectedProfile", "fieldChanges": False, "filterChanges": True}
    v["visual"]["visualContainerObjects"]["padding"] = obj(top=literal(8), bottom=literal(8), left=literal(8), right=literal(8))
    return v


def navigation_button(name, label, destination, x, y, w=250):
    v = mode_button(name, label, destination, x)
    v["position"].update(y=y, width=w)
    return v


def detail_modes(prefix, active):
    return [mode_button(prefix + "_" + destination, label, destination, 28 + 270 * i, active == destination)
            for i, (destination, label) in enumerate([("DigimonDetails", "Profile"), ("DigimonAttacks", "Attacks"), ("DigimonForms", "Related Forms")])]


def detail_selection(prefix):
    # Sync groups require the same slicer type. Keep the image-button selector
    # active but hidden on detail pages, and show its selected name as text.
    selected_profile = gallery(prefix + "_profile_sync", 0, 0, 250, 100, "")
    selected_profile["isHidden"] = True
    name = visual(prefix + "_selected_name", "tableEx", 28, 255, 600, 130, "Selected Digimon", "Profiles", ["Name"])
    name["visual"]["objects"]["grid"][0]["properties"].update(rowPadding=literal(2), imageHeight=literal(20))
    return [selected_profile, name, navigation_button(prefix + "_choose", "Choose Digimon", "Overview", 658, 275)]


def mode_button(name, label, destination, x, active=False):
    v = visual(name, "actionButton", x, 180, 250, 48)
    v["visual"]["objects"] = {"text": [{"properties": {"show": literal(True)}},
        {"properties": {"text": literal(label), "horizontalAlignment": literal("center"),
                         "fontColor": color(NAVY if active else WHITE), "fontSize": literal(15)}, "selector": {"id": "default"}}]}
    v["visual"]["visualContainerObjects"]["background"] = obj(show=literal(True), color=color(CYAN if active else PANEL), transparency=literal(0))
    v["visual"]["visualContainerObjects"]["visualLink"] = obj(show=literal(True), type=literal("PageNavigation"), navigationSection=literal(destination))
    return v


class Project:
    def __init__(self):
        self.tables, self.relationships, self.pages = [], [], []

    def table(self, name, columns, source=None, image_columns=(), hidden=False):
        source = source or csv_m("powerbi_report/data/" + name + ".csv")
        self.tables.append(dict(name=name, isHidden=hidden,
                                columns=[dict(name=c, dataType="string", sourceColumn=c, summarizeBy="none",
                                              **({"dataCategory": "ImageUrl"} if c in image_columns else {"dataCategory": "WebUrl"} if c == "Source" else {})) for c in columns],
                                partitions=[dict(name=name, mode="import", source=dict(type="m", expression=source.splitlines()))]))

    def relate(self, many, many_col, one="Profiles", one_col="Digimon ID", both=False):
        self.relationships.append(dict(name=hashlib.md5(f"{many}.{many_col}-{one}.{one_col}".encode()).hexdigest(),
                                       fromTable=many, fromColumn=many_col, toTable=one, toColumn=one_col,
                                       fromCardinality="many", toCardinality="one", crossFilteringBehavior="bothDirections" if both else "oneDirection"))

    def page(self, name, title, subtitle, visuals, slicers=(), mutual=False, hidden=False, display_name=None, nonfiltering_slicers=()):
        navigation = []
        for index, (destination, label) in enumerate([("Overview", "Overview"), ("DigimonDetails", "Digimon Details"), ("Groups", "Groups"), ("Fusion", "Fusion"), ("Digivolution", "Digivolution")]):
            button = mode_button(name + "_nav_" + destination, label, destination, 420 + 168 * index,
                                 active=(destination == name or destination == "Fusion" and name == "FindRecipe" or destination == "DigimonDetails" and name in {"DigimonAttacks", "DigimonForms"}))
            button["position"].update(y=18, width=158, height=42)
            button["visual"]["objects"]["text"][1]["properties"]["fontSize"] = literal(11)
            navigation.append(button)
        header = [text(name + "_brand", "DIGIMON EXPLORER", 28, 16, 370, 48, 24, CYAN),
                  *navigation,
                  text(name + "_title", title, 28, 80, 1200, 50, 26, WHITE),
                  text(name + "_subtitle", subtitle, 28, 135, 900, 38, 12),
                  text(name + "_footer", "Source: DigimonWiki  |  Personal research project  |  Media context varies by source", 28, 870, 1224, 30, 10)]
        clear = visual(name + "_clear", "actionButton", 1022, 132, 230, 42)
        clear["visual"]["objects"] = {"text": [{"properties": {"show": literal(True)}},
            {"properties": {"text": literal("Reset Filters"), "horizontalAlignment": literal("center"), "fontColor": color(WHITE), "fontSize": literal(13)}, "selector": {"id": "default"}}]}
        clear["visual"]["visualContainerObjects"]["visualLink"] = obj(show=literal(True), type=literal("ClearAllSlicers"), tooltipPlaceholderText=literal("Clear all slicers on this page"))
        all_visuals = header + [clear] + visuals
        for v in all_visuals:
            v["position"]["y"] = round(v["position"]["y"] * 720 / 910, 2)
            v["position"]["height"] = round(v["position"]["height"] * 720 / 910, 2)
            if v["visual"]["visualType"] == "textbox":
                v["position"]["height"] = max(v["position"]["height"], 60 if v["name"].endswith(("_brand", "_title")) else 38)
                v["position"]["y"] = min(v["position"]["y"], 680)
        interaction = []
        indexes = {s: i for i, s in enumerate(slicers)}
        for src in all_visuals:
            for target in all_visuals:
                if src["name"] == target["name"]:
                    continue
                source_name, target_name = src["name"], target["name"]
                can_filter = source_name in indexes and source_name not in nonfiltering_slicers and (mutual or target_name not in indexes or indexes[source_name] < indexes[target_name])
                interaction.append(dict(source=source_name, target=target_name, type="DataFilter" if can_filter else "NoFilter"))
        page = {"$schema": SCHEMA + "fabric/item/report/definition/page/2.1.0/schema.json", "name": name, "displayName": display_name or title.split(" | ")[0],
                "displayOption": "FitToPage", "width": 1280, "height": 720,
                "objects": {"background": obj(color=color(NAVY), transparency=literal(0))}, "visualInteractions": interaction}
        if hidden:
            page["visibility"] = "HiddenInViewMode"
        folder = OUT / "Digimon.Report/definition/pages" / name
        old_navigation = folder / "visuals" / (name + "_nav") / "visual.json"
        if old_navigation.exists():
            old_navigation.unlink()
            old_navigation.parent.rmdir()
        if name == "Fusion":
            for retired in ("reverse_fusion_name", "reverse_fusion_table", "fusion_hint"):
                old = folder / "visuals" / retired / "visual.json"
                if old.exists():
                    old.unlink()
                    old.parent.rmdir()
        save_json(folder / "page.json", page)
        # Retire visuals removed by a redesigned page; backups precede rebuilding.
        current_names = {v["name"] for v in all_visuals}
        if (folder / "visuals").exists():
            for old in (folder / "visuals").glob('*/visual.json'):
                if old.parent.name not in current_names:
                    old.unlink()
                    if not any(old.parent.iterdir()):
                        old.parent.rmdir()
        for v in all_visuals:
            save_json(folder / "visuals" / v["name"] / "visual.json", v)
        self.pages.append(name)

    def save(self):
        main_pages = ["Overview", "DigimonDetails", "Groups", "Fusion", "Digivolution"]
        self.pages = [name for name in main_pages if name in self.pages] + [name for name in self.pages if name not in main_pages]
        save_json(OUT / "Digimon.pbip", {"$schema": SCHEMA + "fabric/pbip/pbipProperties/1.0.0/schema.json", "version": "1.0", "artifacts": [{"report": {"path": "Digimon.Report"}}], "settings": {"enableAutoRecovery": True}})
        save_json(OUT / "Digimon.Report/definition.pbir", {"$schema": SCHEMA + "fabric/item/report/definitionProperties/2.0.0/schema.json", "version": "4.0", "datasetReference": {"byPath": {"path": "../Digimon.SemanticModel"}}})
        save_json(OUT / "Digimon.Report/definition/version.json", {"$schema": SCHEMA + "fabric/item/report/definition/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
        save_json(OUT / "Digimon.Report/definition/report.json", {"$schema": SCHEMA + "fabric/item/report/definition/report/3.3.0/schema.json", "themeCollection": {}})
        save_json(OUT / "Digimon.Report/definition/pages/pages.json", {"$schema": SCHEMA + "fabric/item/report/definition/pagesMetadata/1.1.0/schema.json", "pageOrder": self.pages, "activePageName": self.pages[0]})
        save_json(OUT / "Digimon.SemanticModel/definition.pbism", {"$schema": SCHEMA + "fabric/item/semanticModel/definitionProperties/1.0.0/schema.json", "version": "4.2"})
        save_json(OUT / "Digimon.SemanticModel/model.bim", {"name": "Digimon Explorer", "compatibilityLevel": 1600,
                  "model": {"culture": "en-US", "defaultPowerBIDataSourceVersion": "powerBI_V3", "sourceQueryCulture": "en-US",
                            "expressions": [{"name": "DataRoot", "kind": "m", "expression": json.dumps(ROOT.as_posix())}],
                            "tables": self.tables, "relationships": self.relationships}})
        (OUT / ".gitignore").write_text("**/.pbi/cache.abf\n**/.pbi/localSettings.json\n", encoding="utf-8")


def csv_m(path):
    return ('let\n    Source = Csv.Document(File.Contents(DataRoot & "' + "/" + path + '"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),\n'
            '    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),\n'
            '    Text = Table.TransformColumnTypes(Headers, List.Transform(Table.ColumnNames(Headers), each {_, type text}))\nin\n    Text')


def image_joins(source, items):
    lines = ["let", "    Base = " + source + ","]
    previous = "Base"
    for i, (id_col, image_col) in enumerate(items):
        lines.append(f'    Join{i} = Table.NestedJoin({previous}, {{"{id_col}"}}, Profiles, {{"Digimon ID"}}, "Picture", JoinKind.LeftOuter),')
        lines.append(f'    Expand{i} = Table.ExpandTableColumn(Join{i}, "Picture", {{"Portrait"}}, {{"{image_col}"}}),')
        previous = f"Expand{i}"
    lines[-1] = lines[-1].removesuffix(",")
    return "\n".join(lines) + "\nin\n    " + previous


def build(data_only=False):
    print('Recovering citations from local cached pages...', flush=True)
    evidence = CachedEvidence(ROOT)
    cached_portraits = {}
    profile_path = OUT / "data/Profiles.csv"
    if "--reuse-thumbnails" in sys.argv and profile_path.exists():
        with profile_path.open(encoding="utf-8-sig", newline="") as stream:
            cached_portraits = {r["Digimon ID"]: r["Portrait"] for r in csv.DictReader(stream)}
    props = defaultdict(lambda: defaultdict(list))
    for row in read("DigimonProperty"):
        props[row["digimon_id"]][row["property_type"]].append(row["value"])
    group_names = {r["group_id"]: r["name"] for r in read("Group")}
    for row in read("DigimonGroup"):
        if row["membership_type"] == "member":
            props[row["digimon_id"]]["groups"].append(group_names[row["group_id"]])
    profiles = []
    for r in read("Digimon"):
        picture = ""
        image_path = ROOT / "powerbi_assets" / (r["digimon_id"] + ".png")
        if data_only and r.get("image_path"):
            image_path = ROOT / r["image_path"]
        if image_path.exists() and r["digimon_id"] in cached_portraits and profile_path.stat().st_mtime >= image_path.stat().st_mtime:
            picture = cached_portraits[r["digimon_id"]]
        elif image_path.exists():
            with Image.open(image_path) as image:
                if data_only and image.format == "JPEG" and max(image.size) <= 160:
                    # State previews already contain report JPEGs. Preserve bytes
                    # to prevent repeated lossy compression and needless CSV diffs.
                    stream = io.BytesIO(image_path.read_bytes())
                else:
                    image.thumbnail((160, 160), Image.Resampling.LANCZOS)
                    background = Image.new("RGB", image.size, "#F1F4F8")
                    if image.mode == "RGBA":
                        background.paste(image, mask=image.getchannel("A"))
                    else:
                        background.paste(image.convert("RGB"))
                    stream = io.BytesIO()
                    background.save(stream, format="JPEG", quality=76, optimize=True)
                picture = "data:image/jpeg;base64," + base64.b64encode(stream.getvalue()).decode()
                if len(picture) > 32000:
                    raise ValueError("Image exceeds Power BI text cell budget: " + r["name"])
        row = {"Digimon ID": r["digimon_id"], "Name": r["name"], "Description": r["description"], "Portrait": picture, "Source": r["source_url"]}
        for label, raw in [("Level", "level"), ("Type", "type"), ("Attribute", "attribute"), ("Family", "family"), ("Group", "groups"), ("Size", "size")]:
            row[label] = " / ".join(dict.fromkeys(props[r["digimon_id"]][raw])) or "Not recorded"
        profiles.append(row)
    project = Project()
    project.table("Profiles", write_data("Profiles", profiles), image_columns=["Portrait"])
    search_rows = [{"Digimon ID": r["digimon_id"], "Search Name": r["search_name"]} for r in read("DigimonSearch")]
    project.table("Search", write_data("Search", search_rows))
    project.relate("Search", "Digimon ID", both=True)
    ids = {r["Digimon ID"]: r for r in profiles}
    metadata = [{"Digimon ID": did, "Property": label, "Value": value} for did, values in props.items()
                for raw, label in [("level", "Level"), ("type", "Type"), ("attribute", "Attribute"), ("family", "Family"), ("groups", "Group"), ("size", "Size")]
                for value in dict.fromkeys(values[raw])]
    project.table("Properties", write_data("Properties", metadata))
    project.relate("Properties", "Digimon ID")
    group_details = {r["name"]: r for r in read("Group")}
    for raw, label in [("level", "Level"), ("type", "Type"), ("attribute", "Attribute"), ("groups", "Group")]:
        bridge = [{"Digimon ID": did, label: value} for did, values in props.items() for value in dict.fromkeys(values[raw])]
        dim = [{label: value} for value in sorted({r[label] for r in bridge})]
        if label == "Group":
            for item in dim:
                detail = group_details.get(item["Group"], {})
                item.update(Description=detail.get("description") or "Description unavailable in the current dataset.",
                            Source=detail.get("source_url", ""))
        project.table(label, write_data(label, dim))
        project.table(label + "Link", write_data(label + "Link", bridge), hidden=True)
        project.relate(label + "Link", "Digimon ID", both=True)
        project.relate(label + "Link", label, label, label, both=True)
    attacks = [{"Digimon ID": r["digimon_id"], "Attack Name": r["name"], "Description": r["description"] or "Description unavailable"} for r in read("DigimonAttack")]
    project.table("Attacks", write_data("Attacks", attacks))
    project.relate("Attacks", "Digimon ID")
    variation = [{"Digimon ID": r["digimon_id"], "Variation": ids[r["variation_id"]]["Name"], "Portrait": ids[r["variation_id"]]["Portrait"]} for r in read("DigimonVariation")]
    project.table("Variations", write_data("Variations", variation), image_columns=["Portrait"])
    project.relate("Variations", "Digimon ID")
    related = related_forms(read("RelationshipEvidence"), evidence, {did: r["Name"] for did, r in ids.items()})
    project.table("RelatedForms", write_data("RelatedForms", related))
    project.relate("RelatedForms", "Digimon ID")
    lateral = [r for r in related if r["Relationship"].startswith("Lateral")]
    project.table("LateralForms", write_data("LateralForms", lateral))
    project.table("LateralSelector", write_data("LateralSelector", [{"Digimon ID": did, "Digimon": ids[did]["Name"]} for did in sorted({r['Digimon ID'] for r in lateral})]))
    project.relate("LateralForms", "Digimon ID", "LateralSelector", "Digimon ID")
    fusion = [{"Pair ID": '|'.join([r["first_id"], r["second_id"], r["result_id"]]), "First ID": r["first_id"], "First Digimon": r["first_name"], "Second ID": r["second_id"], "Second Digimon": r["second_name"], "Result ID": r["result_id"], "Fusion Result": r["result_name"]} for r in read("FusionPair")]
    fusion_cols = write_data("Fusion", fusion)
    project.table("Fusion", fusion_cols + ["First Portrait", "Second Portrait", "Result Portrait"], source=image_joins('let S = ' + csv_m("powerbi_report/data/Fusion.csv") + ' in S', [("First ID", "First Portrait"), ("Second ID", "Second Portrait"), ("Result ID", "Result Portrait")]), image_columns=["First Portrait", "Second Portrait", "Result Portrait"])
    raw_paths = read("EvolutionPath")
    path_rows = []
    for r in raw_paths:
        row = {"Path ID": r["path_id"], "Context": "Requirement notes present" if int(r["context_review_count"]) else "No mixed requirement notes", "Endpoint": r["termination_reason"]}
        for i in range(1, 7):
            row[f"Stage {i} ID"], row[f"Stage {i}"] = r[f"stage_{i}_id"], r[f"stage_{i}_name"]
        path_rows.append(row)
    path_cols = write_data("Paths", path_rows)
    project.table("Paths", path_cols + [f"Portrait {i}" for i in range(1, 7)], source=image_joins('let S = ' + csv_m("powerbi_report/data/Paths.csv") + ' in S', [(f"Stage {i} ID", f"Portrait {i}") for i in range(1, 7)]), image_columns=[f"Portrait {i}" for i in range(1, 7)])
    catalog, ingredient_rows, source_rows = canonical_recipes(read("FusionRecipe"), read("FusionIngredient"), {did: r["Name"] for did, r in ids.items()})
    catalog, source_rows = enrich_recipes(catalog, source_rows, read("FusionRecipe"), evidence)
    project.table("RecipeCatalog", write_data("RecipeCatalog", catalog))
    ingredient_columns = write_data("RecipeIngredients", ingredient_rows)
    project.table("RecipeIngredients", ingredient_columns + ["Portrait"], source=image_joins('let S = ' + csv_m("powerbi_report/data/RecipeIngredients.csv") + ' in S', [("Digimon ID", "Portrait")]), image_columns=["Portrait"])
    project.table("RecipeSources", write_data("RecipeSources", source_rows))
    project.relate("RecipeIngredients", "Recipe ID", "RecipeCatalog", "Recipe ID")
    project.relate("RecipeSources", "Recipe ID", "RecipeCatalog", "Recipe ID")
    recipe_metadata = [{"Recipe ID": r["Recipe ID"], "Property": label, "Value": r[label]} for r in catalog
                       for label in ("Ingredient Count", "Source Count", "Context", "Requirements", "Review Status")]
    project.table("RecipeDetails", write_data("RecipeDetails", recipe_metadata))
    project.relate("RecipeDetails", "Recipe ID", "RecipeCatalog", "Recipe ID")
    recipe_lookup = {r['recipe_id']: r for r in read('FusionRecipe')}
    pair_names = {r['Pair ID']: r['Fusion Result'] for r in fusion}
    fusion_evidence = []
    for r in read('FusionPairEvidence'):
        pair_id = '|'.join([r['first_id'], r['second_id'], r['result_id']])
        recipe = recipe_lookup[r['recipe_id']]
        recovered = evidence.recipe(recipe)
        fusion_evidence.append({'Pair ID': pair_id, 'Fusion Result': pair_names[pair_id],
                                'Source / Context': recovered.pop('Context'), **recovered,
                                'Requirements': recipe.get('requirements') or (recipe['notes'] if recipe['notes'] and 'labels recovered' not in recipe['notes'] else '') or 'Not separately recorded',
                                'Source': recipe['source_url']})
    project.table('FusionEvidence', write_data('FusionEvidence', fusion_evidence))
    project.relate('FusionEvidence', 'Pair ID', 'Fusion', 'Pair ID')
    reverse_evolution = [{"Selected Digimon": r["selected_name"], "Previous Form": r["predecessor_name"]} for r in read("ReverseEvolution")]
    project.table("PreviousForms", write_data("PreviousForms", reverse_evolution))

    if not data_only:
        render_pages(project)
        project.save()
    summary = dict(tables=len(project.tables), relationships=len(project.relationships), pages=project.pages, top_level_pages=5,
                   canonical_recipes=len(catalog), recipe_evidence_rows=len(source_rows), portraits=sum(bool(p["Portrait"]) for p in profiles), maximum_image_text_length=max(len(p["Portrait"]) for p in profiles), dax_measures=0)
    save_json(OUT / ("data_build_summary.json" if data_only else "build_summary.json"), summary)
    print(json.dumps(summary, indent=2))


def render_pages(project):
    overview = [slicer("overview_name", "Search", "Search Name", 28, 180, 380, "Search Digimon")]
    for i, name in enumerate(["Level", "Attribute", "Type", "Group"]):
        overview.append(slicer("overview_" + name.lower(), name, name, 428 + 208 * i, 180, 196, name,
                               sync="SelectedGroup" if name == "Group" else False))
    overview += [gallery("overview_gallery", 28, 292, 1224, 480, "Digimon Gallery"),
                 navigation_button("overview_view_details", "View Details", "DigimonDetails", 28, 797),
                 navigation_button("overview_explore_group", "Explore Group", "Groups", 298, 797),
                 text("overview_gallery_hint", "Select a portrait, then View Details. Scroll for more.", 580, 797, 672, 48, 11)]
    project.page("Overview", "Overview", "Search any part of a name or use the connected filters. Select a portrait to explore its full profile.", overview,
                 ["overview_name", "overview_level", "overview_attribute", "overview_type", "overview_group", "overview_gallery"], mutual=True)
    variations_visual = visual("details_variations", "tableEx", 358, 657, 894, 188, "Variations", "Variations", ["Variation", "Portrait"])
    variations_visual["visual"]["objects"]["grid"][0]["properties"].update(imageHeight=literal(65), rowPadding=literal(2))
    detail = detail_modes("profile_mode", "DigimonDetails") + detail_selection("details") + [
              visual("details_image", "tableEx", 28, 399, 310, 238, "Portrait", "Profiles", ["Portrait"]),
              visual("details_metadata", "tableEx", 28, 657, 310, 188, "Classification", "Properties", ["Property", "Value"]),
              visual("details_description", "tableEx", 358, 399, 894, 238, "Full Description", "Profiles", ["Description"]), variations_visual]
    next(v for v in detail if v["name"] == "details_image")["visual"]["objects"]["grid"][0]["properties"]["imageHeight"] = literal(110)
    project.page("DigimonDetails", "Digimon Details", "Profile, classification and variations. Open Attacks or Related Forms for more detail.", detail, ["details_profile_sync"])
    groups = [slicer("groups_name", "Group", "Group", 28, 180, 420, "Select Group", sync="SelectedGroup"),
              visual("groups_description", "tableEx", 28, 292, 420, 553, "About This Group", "Group", ["Description"]),
              gallery("groups_gallery", 468, 292, 784, 480, "Group Members"),
              navigation_button("groups_view_details", "View Details", "DigimonDetails", 1002, 797),
              text("groups_hint", "Choose a member, then View Details.", 468, 797, 510, 48, 11)]
    project.page("Groups", "Groups", "Choose a group to read its description and browse its members.", groups, ["groups_name", "groups_gallery"],
                 nonfiltering_slicers=["groups_gallery"])
    attacks_view = detail_modes("attacks_mode", "DigimonAttacks") + detail_selection("attacks") + [
                    visual("attacks_portrait", "tableEx", 28, 399, 310, 446, "Portrait", "Profiles", ["Portrait"]),
                    visual("attacks_list", "tableEx", 358, 399, 894, 446, "Attacks", "Attacks", ["Attack Name", "Description"])]
    project.page("DigimonAttacks", "Digimon Details | Attacks", "Recorded attack names and descriptions for the selected Digimon.", attacks_view, ["attacks_profile_sync"], hidden=True, display_name="Attacks")
    forms_view = detail_modes("forms_mode", "DigimonForms") + detail_selection("forms") + [
                  visual("forms_list", "tableEx", 28, 399, 1224, 446, "Related Forms", "RelatedForms", ["Relationship", "Form", "Context", "Requirements", "Citation", "Source"])]
    project.page("DigimonForms", "Digimon Details | Related Forms", "Prior, next and lateral forms remain distinct. Citations come from the saved source pages.", forms_view, ["forms_profile_sync"], hidden=True, display_name="Related Forms")
    fusion_visuals = [mode_button("fusion_combine_mode", "Combine Two", "Fusion", 28, True),
                      mode_button("fusion_recipe_mode", "Find Recipe", "FindRecipe", 298),
                      slicer("fusion_first", "Fusion", "First Digimon", 28, 255, 580, "First Digimon", "WarGreymon"),
                      slicer("fusion_second", "Fusion", "Second Digimon", 630, 255, 622, "Second Digimon"),
                      visual("fusion_result", "tableEx", 28, 367, 1224, 230, "Recorded Fusion Results", "Fusion", ["First Digimon", "First Portrait", "Second Digimon", "Second Portrait", "Fusion Result", "Result Portrait"]),
                      visual("fusion_context", "tableEx", 28, 617, 1224, 228, "Source Context and Review Status", "FusionEvidence", ["Fusion Result", "Source / Context", "Requirements", "Review Status", "Citation", "Source"])]
    project.page("Fusion", "Fusion", "Recorded relationships may depend on a film, game or profile. Use Find Recipe for complete ingredient lists.", fusion_visuals, ["fusion_first", "fusion_second"])
    evolution = []
    for i in range(1, 7):
        evolution.append(slicer(f"evolution_stage{i}", "Paths", f"Stage {i}", 28 + 206 * (i - 1), 180, 194, f"Stage {i}", {1: "Agumon", 2: "Greymon", 3: "MetalGreymon (Vaccine)", 4: "WarGreymon"}.get(i)))
        evolution.append(visual(f"evolution_image{i}", "tableEx", 28 + 206 * (i - 1), 292, 194, 180, f"Stage {i}", "Paths", [f"Portrait {i}"]))
    evolution += [slicer("evolution_context", "Paths", "Context", 28, 500, 420, "Requirement Notes"),
                  slicer("reverse_evolution_name", "PreviousForms", "Selected Digimon", 28, 612, 420, "Find Previous Forms", "WarGreymon"),
                  visual("reverse_evolution_table", "tableEx", 28, 724, 420, 121, "Previous Forms", "PreviousForms", ["Previous Form"]),
                  slicer("lateral_name", "LateralSelector", "Digimon", 468, 500, 784, "Explore Lateral Forms (Independent Lookup)", "Omnimon Zwart"),
                  visual("lateral_forms", "tableEx", 468, 612, 784, 233, "Lateral Transformations", "LateralForms", ["Relationship", "Form", "Context", "Citation", "Source"])]
    project.page("Digivolution", "Digivolution", "Choose stages left to right; reset later choices before changing earlier ones. Lateral lookup is independent.", evolution, [f"evolution_stage{i}" for i in range(1, 7)] + ["evolution_context", "reverse_evolution_name", "lateral_name"])
    ingredient_visual = visual("recipe_ingredients", "tableEx", 468, 475, 784, 370, "All Ingredients for the Selected Recipe", "RecipeIngredients", ["Recipe", "Portrait", "Ingredient", "Quantity"])
    ingredient_visual["visual"]["objects"]["grid"][0]["properties"].update(imageHeight=literal(20), rowPadding=literal(2))
    ingredient_visual["visual"]["objects"]["values"][0]["properties"]["fontSize"] = literal(12)
    formula_visual = visual("recipe_summary", "tableEx", 468, 255, 784, 200, "Complete Recipe", "RecipeCatalog", ["Formula"])
    formula_visual["visual"]["objects"]["grid"][0]["properties"]["rowPadding"] = literal(4)
    formula_visual["visual"]["objects"]["values"][0]["properties"]["fontSize"] = literal(12)
    recipe_visuals = [mode_button("recipe_combine_mode", "Combine Two", "Fusion", 28),
                      mode_button("recipe_find_mode", "Find Recipe", "FindRecipe", 298, True),
                      slicer("recipe_result", "RecipeCatalog", "Result", 28, 255, 420, "Find Ingredients for", "CuteShoutmon"),
                      slicer("recipe_variant", "RecipeCatalog", "Recipe", 28, 367, 420, "Choose Recipe"),
                      formula_visual,
                      visual("recipe_counts", "tableEx", 28, 485, 420, 175, "Recipe Details and Context", "RecipeDetails", ["Property", "Value"]),
                      visual("recipe_sources", "tableEx", 28, 680, 420, 165, "Supporting Citations", "RecipeSources", ["Source Type", "Context", "Citation", "Source"]), ingredient_visual]
    project.page("FindRecipe", "Fusion | Find Recipe", "Citations recovered from saved pages. Recorded recipes and their requirements have not been independently verified.", recipe_visuals, ["recipe_result", "recipe_variant"], hidden=True, display_name="Find Recipe")


if __name__ == "__main__":
    build(data_only="--data-only" in sys.argv)
