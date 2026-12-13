import base64
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image
from scripts.incremental_wiki import article_path, check_pages
from scripts.scrape_digimon import WikiClient, main
from scripts.scraper_state import pack, restore
from scripts.prepare_powerbi import Resolver


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.client = WikiClient(self.root, delay=0, incremental=True)
        self.addCleanup(self.client.session.close)

    def cached(self, title, revision=10):
        path = article_path(self.client, title)
        path.write_text(json.dumps({"title": title, "pageid": 1, "revid": revision,
                                    "text": {"*": "<p>cached</p>"}}), encoding="utf-8")
        return path

    def metadata(self, title="Agumon", revision=10, touched="2026-12-01T00:00:00Z"):
        return {"query": {"pages": {"1": {"title": title, "pageid": 1,
                                          "lastrevid": revision, "touched": touched}}}}

    def test_unchanged_page_never_downloads_article(self):
        self.cached("Agumon")
        self.client.api = Mock(return_value=self.metadata())
        check_pages(self.client, ["Agumon"])
        self.assertEqual(self.client.article("Agumon")["revid"], 10)
        self.client.api.assert_called_once()
        self.assertEqual(self.client.incremental_stats["articles_downloaded"], 0)

    def test_changed_page_downloads_and_replaces_cache(self):
        self.cached("Agumon")
        self.client.api = Mock(side_effect=[self.metadata(revision=11),
            {"parse": {"title": "Agumon", "pageid": 1, "revid": 11, "text": {"*": "new description"}}}])
        check_pages(self.client, ["Agumon"])
        self.assertEqual(self.client.article("Agumon")["text"]["*"], "new description")
        self.assertEqual(self.client.incremental_stats["new_or_changed"], ["Agumon"])
        self.assertEqual(self.client.incremental_stats["articles_downloaded"], 1)

    def test_new_page_is_downloaded(self):
        self.client.api = Mock(side_effect=[self.metadata(),
            {"parse": {"title": "Agumon", "pageid": 1, "revid": 10, "text": {"*": "new"}}}])
        self.client.article("Agumon")
        self.assertTrue(article_path(self.client, "Agumon").exists())
        self.assertEqual(self.client.incremental_stats["articles_downloaded"], 1)

    def test_template_invalidation_refreshes_same_revision(self):
        self.cached("Agumon")
        versions = {"Agumon": {"touched": "2026-01-01T00:00:00Z"}}
        (self.client.cache / "remote_versions.json").write_text(json.dumps(versions))
        self.client.api = Mock(return_value=self.metadata())
        check_pages(self.client, ["Agumon"])
        self.assertFalse(article_path(self.client, "Agumon").exists())

    def test_renamed_page_refreshes_even_with_same_revision(self):
        path = self.cached("Agumon")
        data = self.metadata(title="Agumon (renamed)")
        data["query"]["redirects"] = [{"from": "Agumon", "to": "Agumon (renamed)"}]
        self.client.api = Mock(return_value=data)
        check_pages(self.client, ["Agumon"])
        self.assertFalse(path.exists())

    def test_redirect_reuses_canonical_article(self):
        self.cached("Omegamon").write_text(json.dumps({"title": "Omnimon", "pageid": 1, "revid": 10}))
        data = self.metadata(title="Omnimon")
        data["query"]["redirects"] = [{"from": "Omegamon", "to": "Omnimon"}]
        self.client.api = Mock(return_value=data)
        check_pages(self.client, ["Omegamon"])
        self.assertTrue(article_path(self.client, "Omegamon").exists())

    def test_metadata_failure_preserves_saved_article(self):
        path = self.cached("Agumon")
        self.client.api = Mock(return_value={"query": {"pages": {"-1": {"title": "Agumon", "missing": ""}}}})
        with self.assertRaisesRegex(ValueError, "Unable to check"):
            check_pages(self.client, ["Agumon"])
        self.assertTrue(path.exists())

    def test_revision_checks_are_batched(self):
        def metadata(**kwargs):
            pages = {str(i): {"pageid": i, "title": title, "lastrevid": 10}
                     for i, title in enumerate(kwargs["titles"].split("|"), 1)}
            return {"query": {"pages": pages}}
        self.client.api = Mock(side_effect=metadata)
        check_pages(self.client, [f"Species {i}" for i in range(85)])
        self.assertEqual(self.client.api.call_count, 3)

    def test_category_listing_is_refetched(self):
        (self.client.cache / "category.json").write_text('[{"title":"Old"}]')
        self.client.api = Mock(return_value={"query": {"categorymembers": [{"title": "New"}]}})
        self.assertEqual(self.client.category_pages(), [{"title": "New"}])

    def test_existing_image_uses_preview_without_network(self):
        import hashlib
        url = "https://example.com/agumon.webp"
        image = self.root / "images" / ("digimon_agumon_" + hashlib.sha256(url.encode()).hexdigest()[:10] + ".webp")
        image.parent.mkdir()
        image.write_bytes(b"existing cached image")
        self.client.get = Mock(side_effect=AssertionError("Unexpected image download"))
        record = {"name": "Agumon", "main_image_url": url}
        self.client.download_image(record)
        self.client.get.assert_not_called()
        self.assertEqual(record["image_status"], "downloaded")

    def test_known_general_page_is_audited_and_unknown_pages_still_fail(self):
        for title, expected in (("Trailmon", 0), ("Unknown species", 1)):
            self.cached(title)
            with patch("sys.argv", ["scrape_digimon.py", "--pages", title, "--offline", "--output", str(self.root)]):
                self.assertEqual(main(), expected)
            report = json.loads((self.root / "field_report.json").read_text(encoding="utf-8"))
            self.assertEqual(bool(report["skipped_pages"]), title == "Trailmon")

    def test_unchanged_species_reuses_record_without_parsing_html(self):
        self.cached("Agumon")
        previous = {"name": "Agumon", "page_id": 1, "revision_id": 10,
                    "description": "retained description", "fields": {}, "field_labels": {},
                    "attacks": [], "main_image_url": "", "main_image_path": "",
                    "image_status": "missing", "source_url": "https://example.com/Agumon", "warnings": []}
        (self.root / "records.json").write_text(json.dumps([previous]))
        with patch("sys.argv", ["scrape_digimon.py", "--pages", "Agumon", "--offline", "--output", str(self.root)]), patch("scripts.scrape_digimon.parse_species", side_effect=AssertionError("Unexpected parse")):
            self.assertEqual(main(), 0)
        saved = json.loads((self.root / "records.json").read_text(encoding="utf-8"))
        self.assertEqual(saved[0]["description"], "retained description")


class PortableEvidenceTests(unittest.TestCase):
    def test_aliases_do_not_change_when_runner_directory_changes(self):
        records = [{"page_id": 1, "name": "Agumon", "source_url": "https://digimon.fandom.com/wiki/Agumon"}]
        with tempfile.TemporaryDirectory() as temporary:
            outputs = []
            for name in ("first-run", "second-run"):
                root = Path(temporary) / name
                groups = root / "groups_output/cache"
                full = root / "full_output/cache"
                groups.mkdir(parents=True)
                full.mkdir(parents=True)
                (groups / "resolved_titles.json").write_text(json.dumps({"Agumon alias": {"page_id": 1, "exists": True}}))
                (groups / "query.json").write_text(json.dumps({"query": {"redirects": [{"from": "Agumon redirect", "to": "Agumon"}]}}))
                (full / "article.json").write_text(json.dumps({"pageid": 1, "revid": 10, "text": {"*": '<aside><div data-source="name"><span lang="ja-Latn-hepburn">Agumon Romanized</span></div></aside>'}}))
                resolver = Resolver(records, groups)
                resolver.enrich(records, full)
                outputs.append((resolver.redirects, resolver.evidence, resolver.alias_evidence))
            self.assertEqual(outputs[0], outputs[1])
            self.assertTrue(outputs[0][2])
            self.assertTrue(all(value.startswith(("groups_output/cache/", "full_output/cache/")) for value in outputs[0][1].values()))


class StateTests(unittest.TestCase):
    def test_rejects_archive_traversal_before_extracting(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "bad.zip"
            with zipfile.ZipFile(archive, "w") as target:
                target.writestr("full_output/ok.json", "{}")
                target.writestr("full_output/../../escaped", "bad")
            with self.assertRaisesRegex(ValueError, "Unsafe"):
                restore(root / "out", archive)
            self.assertFalse((root / "out/full_output/ok.json").exists())

    def test_pack_restore_preserves_cached_html_and_previews(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image = io.BytesIO()
            Image.new("RGB", (2, 2), "red").save(image, format="JPEG")
            profile = root / "powerbi_report/data/Profiles.csv"
            profile.parent.mkdir(parents=True)
            profile.write_text("Digimon ID,Portrait\nD1,\"data:image/jpeg;base64," + base64.b64encode(image.getvalue()).decode() + "\"\n")
            for folder, name, data in (("full_output", "records.json", [{"page_id": 1, "main_image_path": "images/a.webp"}]),
                                       ("groups_output", "group_records.json", []),
                                       ("digifuse_output", "recipes.json", [])):
                cache = root / folder / "cache"
                cache.mkdir(parents=True)
                (root / folder / name).write_text(json.dumps(data))
                (cache / "article.json").write_text('{"text":"retained HTML"}')
            archive = root / "snapshot.zip"
            pack(root, archive)
            out = root / "restored"
            restore(out, archive)
            self.assertEqual((out / "full_output/cache/article.json").read_text(), '{"text":"retained HTML"}')
            with Image.open(out / "full_output/images/a.webp") as saved:
                self.assertEqual(saved.size, (2, 2))


if __name__ == "__main__":
    unittest.main()
