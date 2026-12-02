import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import export_json  # noqa: E402


class TestLettersInArchive(unittest.TestCase):
    """每周来信按日期进对应月份，不看tier(2026-12-02)。"""

    def test_load_letters_keeps_fields_and_skips_before_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            idx = Path(tmp) / "index.json"
            idx.write_text(json.dumps({"letters": [
                {"id": "be-671", "series": "Benedict's Newsletter", "author": "Benedict Evans",
                 "number": 671, "title": "No. 671", "subtitle": "", "date": "2026-12-01",
                 "link": "https://us6.campaign-archive.com/?u=x&id=y", "links_count": 31},
                {"id": "jc-1", "series": "J", "author": "T", "number": 1, "title": "old",
                 "subtitle": "", "date": "2000-01-01", "link": "https://x", "links_count": 2},
            ]}), encoding="utf-8")
            orig = export_json.LETTERS_INDEX
            export_json.LETTERS_INDEX = idx
            try:
                got = export_json.load_letters()
            finally:
                export_json.LETTERS_INDEX = orig
        self.assertEqual(got, [{"author": "Benedict Evans", "series": "Benedict's Newsletter",
                                "title": "No. 671", "link": "https://us6.campaign-archive.com/?u=x&id=y",
                                "date": "2026-12-01", "links_count": 31}])


if __name__ == "__main__":
    unittest.main()
