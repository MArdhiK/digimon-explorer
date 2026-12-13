import json
import tempfile
import unittest
from pathlib import Path

try:
    from PIL import Image
    from scripts.prepare_image_assets import prepare
except ModuleNotFoundError:
    Image = None


@unittest.skipUnless(Image is not None, "Install Pillow or run with the documented image-processing Python")
class ImageTests(unittest.TestCase):
    def test_conversion_preserves_pixels_and_flags_bad_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "powerbi_data").mkdir()
            (root / "groups_output").mkdir()
            (root / "full_output/images").mkdir(parents=True)
            (root / "powerbi_data/Group.csv").write_text("group_id,name\n", encoding="utf-8")
            (root / "groups_output/group_records.json").write_text("[]", encoding="utf-8")
            source = root / "full_output/images/one.webp"
            Image.new("RGBA", (3, 4), (20, 80, 140, 120)).save(source, lossless=True)
            (root / "full_output/images/bad.webp").write_bytes(b"not an image")
            records = [dict(page_id=i, name=str(i), main_image_path=path) for i, path in
                       [(1, "images/one.webp"), (2, "images/bad.webp"), (3, "")]]
            (root / "full_output/records.json").write_text(json.dumps(records), encoding="utf-8")
            rows = {r["digimon_id"]: r for r in prepare(root, root / "assets")}
            self.assertEqual(rows["D1"]["status"], "png_verified_hosting_required")
            self.assertEqual(rows["D2"]["status"], "conversion_failed")
            self.assertEqual(rows["D3"]["status"], "missing_source")
            with Image.open(source) as before, Image.open(rows["D1"]["png_path"]) as after:
                self.assertEqual(before.convert("RGBA").tobytes(), after.convert("RGBA").tobytes())
            with self.assertRaises(ValueError):
                prepare(root, root / "assets", "file:///not-public")


if __name__ == "__main__":
    unittest.main()
