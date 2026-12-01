import sys
import time
from pathlib import Path

import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fetch import normalize_entry, parsed_time_to_iso, wanted_categories  # noqa: E402


class TestParsedTimeToIso(unittest.TestCase):
    def test_none_returns_none(self):
        self.assertIsNone(parsed_time_to_iso(None))

    def test_struct_time_converts_to_iso_utc(self):
        struct = time.gmtime(0)  # 1970-01-01T00:00:00Z
        result = parsed_time_to_iso(struct)
        self.assertTrue(result.startswith("1970-01-01T00:00:00"))


class TestNormalizeEntry(unittest.TestCase):
    SOURCE = {"person": "Test Person", "name": "Test Source", "type": "blog", "url": "https://example.com/feed"}

    def test_guid_prefers_id_then_link(self):
        entry = {"id": "abc123", "link": "https://example.com/x"}
        record = normalize_entry(self.SOURCE, entry)
        self.assertEqual(record["guid"], "Test Source::abc123")

    def test_guid_falls_back_to_link(self):
        entry = {"link": "https://example.com/x"}
        record = normalize_entry(self.SOURCE, entry)
        self.assertEqual(record["guid"], "Test Source::https://example.com/x")

    def test_missing_title_defaults(self):
        entry = {"link": "https://example.com/x"}
        record = normalize_entry(self.SOURCE, entry)
        self.assertEqual(record["title"], "(无标题)")

    def test_has_full_text_flag(self):
        entry_with_content = {"link": "https://example.com/x", "content": [{"value": "full text"}]}
        entry_without_content = {"link": "https://example.com/y"}
        self.assertEqual(normalize_entry(self.SOURCE, entry_with_content)["has_full_text"], 1)
        self.assertEqual(normalize_entry(self.SOURCE, entry_without_content)["has_full_text"], 0)

    def test_carries_person_and_source_type(self):
        entry = {"link": "https://example.com/x"}
        record = normalize_entry(self.SOURCE, entry)
        self.assertEqual(record["person"], "Test Person")
        self.assertEqual(record["source_type"], "blog")


if __name__ == "__main__":
    unittest.main()


class TestContentOnlyForRankableItems(unittest.TestCase):
    """DIGEST_START_DATE之前的历史存量永远进不了排序，正文存了也等不到write来清空。"""

    SOURCE = {"name": "S", "person": "P", "type": "blog", "url": "u"}

    def _entry(self, year):
        return {
            "id": f"g{year}", "title": "标题", "link": "l",
            "published_parsed": time.struct_time((year, 8, 1, 0, 0, 0, 4, 213, 0)),
            "content": [{"value": "<p>" + "正文" * 500 + "</p>"}],
        }

    def test_recent_item_keeps_content(self):
        self.assertTrue(normalize_entry(self.SOURCE, self._entry(2026))["content"])

    def test_pre_digest_start_item_stores_no_content(self):
        self.assertIsNone(normalize_entry(self.SOURCE, self._entry(2023))["content"])

    def test_undated_item_stores_no_content(self):
        entry = self._entry(2026)
        del entry["published_parsed"]
        self.assertIsNone(normalize_entry(self.SOURCE, entry)["content"])


class TestWantedCategories(unittest.TestCase):
    """OpenAI的feed靠分类白名单滤掉客户案例，见sources.py。"""

    def test_no_whitelist_keeps_everything(self):
        from fetch import wanted_categories
        self.assertTrue(wanted_categories({"name": "S"}, {"tags": []}))

    def test_whitelist(self):
        from fetch import wanted_categories
        source = {"name": "S", "include_categories": ["Research", "Product"]}
        self.assertTrue(wanted_categories(source, {"tags": [{"term": "Research"}]}))
        self.assertFalse(wanted_categories(source, {"tags": [{"term": "Company"}]}))
        self.assertFalse(wanted_categories(source, {}))  # 没分类的客户案例


class TestPaywallAndAuthors(unittest.TestCase):
    """2026-12-01 加Henrik Karlsson(付费文只给开头)和Paul Ford(Aboard合写博客只收他的)。"""
    PAYWALL = {"person": "H", "name": "H", "type": "blog",
               "paywall_teaser_re": r">\s*Read more\s*</a>\s*</p>\s*$"}

    def test_substack_teaser_is_not_full_text(self):
        teaser = '<p>Opening.</p>\n<p>\n  <a href="https://x/p/a">\n    Read more\n  </a>\n</p>'
        entry = {"link": "https://x/p/a", "content": [{"value": teaser}]}
        self.assertEqual(normalize_entry(self.PAYWALL, entry)["has_full_text"], 0)

    def test_free_post_stays_full_text(self):
        entry = {"link": "https://x/p/b", "content": [{"value": "<p>All of it. Read more books.</p>"}]}
        self.assertEqual(normalize_entry(self.PAYWALL, entry)["has_full_text"], 1)

    def test_include_authors(self):
        src = {"include_authors": ["Paul Ford"]}
        self.assertTrue(wanted_categories(src, {"author": "Paul Ford"}))
        self.assertFalse(wanted_categories(src, {"author": "Rich Ziade"}))
        self.assertTrue(wanted_categories({}, {"author": "Rich Ziade"}))
