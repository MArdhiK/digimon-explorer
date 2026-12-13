import csv
import unittest
from pathlib import Path

from scripts.fusion_report_data import canonical_recipes, RECOVERED_LABEL_NOTE


class RecipeGroupingTests(unittest.TestCase):
    def real_data(self):
        root = Path(__file__).resolve().parents[1] / "powerbi_data"
        def read(name):
            with (root / (name + ".csv")).open(encoding="utf-8-sig", newline="") as stream:
                return list(csv.DictReader(stream))
        names = {r["digimon_id"]: r["name"] for r in read("Digimon")}
        return canonical_recipes(read("FusionRecipe"), read("FusionIngredient"), names)

    def test_cuteshoutmon_one_recipe_two_ingredients_three_sources(self):
        catalog, ingredients, sources = self.real_data()
        cute = [r for r in catalog if r["Result"] == "CuteShoutmon"]
        self.assertEqual(len(cute), 1)
        recipe = cute[0]
        self.assertEqual(recipe["Ingredient Count"], "2")
        self.assertEqual(recipe["Source Count"], "3")
        self.assertEqual({r["Ingredient"] for r in ingredients if r["Recipe ID"] == recipe["Recipe ID"]}, {"Shoutmon", "Cutemon"})
        self.assertEqual(sum(r["Recipe ID"] == recipe["Recipe ID"] for r in sources), 3)

    def test_shoutmon_x7_has_complete_seven_ingredient_option(self):
        catalog, ingredients, _ = self.real_data()
        x7 = [r for r in catalog if r["Result"] == "Shoutmon X7"]
        self.assertEqual(len(x7), 5)
        self.assertEqual(sorted(int(r["Ingredient Count"]) for r in x7), [2, 3, 3, 6, 7])
        seven = next(r for r in x7 if r["Ingredient Count"] == "7")
        expected = {"OmniShoutmon", "ZekeGreymon", "Ballistamon", "Dorulumon", "Starmon (2010 anime)", "Pickmon", "Sparrowmon"}
        self.assertEqual({r["Ingredient"] for r in ingredients if r["Recipe ID"] == seven["Recipe ID"]}, expected)

    def synthetic(self, specs):
        recipes, ingredients = [], []
        for i, (parts, requirements, context, note) in enumerate(specs):
            recipe = dict(recipe_id=str(i), result_id="C", result_name="C", status="matched", requirements=requirements,
                          context=context, notes=note, source_kind="digifuse_chart", source_url=f"https://example.test/{i}", raw_text=str(parts))
            recipes.append(recipe)
            ingredients.extend(dict(recipe_id=str(i), digimon_id=did) for did in parts)
        return recipes, ingredients

    def test_order_does_not_matter_but_quantity_requirements_and_context_do(self):
        specs = [(["A", "B"], "", "game1", ""), (["B", "A"], "", "game1", RECOVERED_LABEL_NOTE),
                 (["A", "A", "B"], "", "game1", ""), (["A", "B"], "special item", "game1", ""),
                 (["A", "B"], "", "game2", "")]
        recipes, ingredients = self.synthetic(specs)
        catalog, rows, sources = canonical_recipes(recipes, ingredients, {"A": "A", "B": "B", "C": "C"})
        self.assertEqual(len(catalog), 4)
        self.assertEqual(len(sources), 5)
        self.assertTrue(any(r["Ingredient"] == "A" and r["Quantity"] == "2" for r in rows))
        reverse = canonical_recipes(list(reversed(recipes)), list(reversed(ingredients)), {"A": "A", "B": "B", "C": "C"})
        self.assertEqual((catalog, rows, sources), reverse)


if __name__ == "__main__":
    unittest.main()
