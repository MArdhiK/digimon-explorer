"""Integration checks for meaning-preserving normalization of the saved data."""
import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from scripts.prepare_powerbi import build, Resolver, evolution_paths


class PreparePowerBITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.temp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.temp.name)
        cls.report = build(cls.root, cls.out)
        cls.tables = {}
        for path in cls.out.glob("*.csv"):
            with path.open(encoding="utf-8-sig", newline="") as stream:
                cls.tables[path.stem] = list(csv.DictReader(stream))
        cls.ids = {r["name"]: r["digimon_id"] for r in cls.tables["Digimon"]}

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_species_preserved_and_references_valid(self):
        self.assertEqual(len(self.tables["Digimon"]), self.report["input_rows"]["species"])
        self.assertTrue(self.report["validation"]["foreign_keys_valid"])
        self.assertEqual(len(self.ids), len(self.tables["Digimon"]))

    def test_fusion_example_and_reversed_order(self):
        a, b, c = (self.ids[n] for n in ("WarGreymon", "MetalGarurumon", "Omnimon"))
        triples = {(r["first_id"], r["second_id"], r["result_id"]) for r in self.tables["FusionPair"]}
        self.assertIn((a, b, c), triples)
        self.assertIn((b, a, c), triples)
        self.assertEqual(len(triples), len(self.tables["FusionPair"]))

    def test_review_recipes_never_enter_pair_selector(self):
        recipes = {r["recipe_id"]: r for r in self.tables["FusionRecipe"]}
        self.assertTrue(any(r["status"] == "requirements_need_review" for r in recipes.values()))
        for pair in self.tables["FusionPairEvidence"]:
            recipe = recipes[pair["recipe_id"]]
            self.assertEqual(recipe["status"], "matched")
            self.assertEqual(recipe["ingredient_count"], "2")

    def test_conditional_evolution_stays_as_evidence(self):
        conditional = [r for r in self.tables["RelationshipEvidence"] if "(w/" in r["raw_value"]]
        self.assertTrue(conditional)
        self.assertTrue(all(not r["target_id"] for r in conditional))
        edges = {(r["from_id"], r["to_id"]) for r in self.tables["Digivolution"]}
        self.assertIn((self.ids["Agumon"], self.ids["Greymon"]), edges)
        self.assertEqual(len(edges), len(self.tables["Digivolution"]))

    def test_groups_preserve_membership_roles_and_stubs(self):
        self.assertTrue(any(r["detail_status"] == "species_infobox_only" for r in self.tables["Group"]))
        self.assertGreater(len({r["membership_type"] for r in self.tables["DigimonGroup"]}), 1)

    def test_no_parentheses_stripping_or_guessed_alias(self):
        resolver = Resolver([dict(name="Agumon", page_id=1, source_url="https://example.test/wiki/Agumon")], self.out)
        self.assertEqual(resolver.resolve("Agumon"), "D1")
        self.assertEqual(resolver.resolve("Agumon X"), "")
        self.assertEqual(resolver.resolve("Agumon (2006 anime)"), "")

    def test_omegamon_search_alias_points_to_omnimon(self):
        matches = [r for r in self.tables["DigimonSearch"] if r["search_name"] == "Omegamon"]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["digimon_id"], self.ids["Omnimon"])
        self.assertTrue(any(r["alias"] == "Omegamon" and r["evidence_kind"] == "romanized_infobox_name"
                            for r in self.tables["AliasEvidence"]))

    def test_path_steps_are_real_edges_without_repeated_species(self):
        edges = {(r["from_id"], r["to_id"]) for r in self.tables["Digivolution"]}
        starts = set()
        for row in self.tables["EvolutionPath"]:
            path = [row[f"stage_{i}_id"] for i in range(1, 7) if row[f"stage_{i}_id"]]
            self.assertEqual(len(path), int(row["node_count"]))
            self.assertEqual(len(path), len(set(path)))
            self.assertTrue(all((a, b) in edges for a, b in zip(path, path[1:])))
            starts.add(path[0])
        self.assertEqual(starts, set(self.ids.values()))

    def test_path_cycles_depth_and_overflow(self):
        dim = [dict(digimon_id=d, name=d, image_url="") for d in "ABCD"]
        edges = [("A", "B"), ("B", "A"), ("B", "C"), ("C", "D")]
        paths, blocked = evolution_paths(edges, dim, stages=3)
        self.assertIn(("B", "A"), blocked)
        self.assertTrue(any(r["stage_1_id"] == "A" and r["termination_reason"] == "depth_limit" for r in paths))
        with self.assertRaisesRegex(ValueError, "Path limit"):
            evolution_paths(edges, dim, stages=3, limit=1)

    def test_source_samples_and_context_review(self):
        self.assertTrue(all(r["status"] == "supported_by_cached_source" for r in self.tables["SampleValidation"]))
        reviews = {(r["from_id"], r["to_id"]) for r in self.tables["EvolutionContextReview"]}
        self.assertIn((self.ids["WarGreymon"], self.ids["Omnimon"]), reviews)

    def test_reverse_fusion_keeps_separate_recipes(self):
        matches = [r for r in self.tables["ReverseFusion"] if r["selected_id"] == self.ids["Omnimon"]]
        grouped = {}
        for row in matches:
            grouped.setdefault(row["recipe_id"], set()).add(row["digimon_id"])
        self.assertIn({self.ids["WarGreymon"], self.ids["MetalGarurumon"]}, grouped.values())
        self.assertGreater(len(grouped), 1)
        backwards = {(r["predecessor_id"], r["selected_id"]) for r in self.tables["ReverseEvolution"]}
        forwards = {(r["from_id"], r["to_id"]) for r in self.tables["Digivolution"]}
        self.assertEqual(backwards, forwards)

    def test_uncited_relationship_is_retained_as_excluded_evidence(self):
        rows = [r for r in self.tables["RelationshipEvidence"] if r["digimon_id"] == self.ids["Monzaemon"]
                and r["raw_value"] == "Lilithmon[citation needed]"]
        self.assertEqual(rows[0]["match_status"], "excluded_by_correction")
        self.assertEqual(len(self.tables["AppliedCorrection"]), 1)

    def test_repeatable_outputs_and_unchanged_sources(self):
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.out.iterdir() if p.is_file()}
        second = build(self.root, self.out)
        after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.out.iterdir() if p.is_file()}
        self.assertEqual({name for name in before if before[name] != after.get(name)}, set())
        self.assertEqual(self.report["input_sha256"], second["input_sha256"])
        for source, digest in second["input_sha256"].items():
            self.assertEqual(digest, hashlib.sha256((self.root / source).read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
