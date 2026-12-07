# SPDX-License-Identifier: AGPL-3.0-or-later
"""The web app's sample PDF must keep demonstrating every feature it describes."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from pdf2md import Options, convert  # noqa: E402
from showcase_pdf import build  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


class Showcase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pdf = build()
        cls.res = convert(cls.pdf, Options(asset_dir="sample_assets"))
        cls.md = cls.res.markdown

    def test_committed_sample_is_current(self):
        with open(os.path.join(ROOT, "web", "sample.pdf"), "rb") as f:
            committed = convert(f.read(), Options(asset_dir="sample_assets")).markdown
        self.assertEqual(committed, self.md, "web/sample.pdf is stale: run python tests/showcase_pdf.py")

    def test_clean_conversion(self):
        self.assertTrue(self.res.stats["text_complete"], self.res.stats["missing"])
        self.assertEqual(self.res.warnings, [])          # hidden text is reported via the stats
        self.assertEqual(self.res.stats["hidden_words"], 9)
        self.assertEqual(self.res.stats["hidden_pages"], 1)
        self.assertEqual(self.res.stats["line_breaks"], {"hyphen_removed_by_document_vocabulary": 1,
                                                         "hyphen_kept_by_document_vocabulary": 1})

    def test_cover_title_and_running_text(self):
        self.assertTrue(self.md.startswith('<!-- Page 1 -->\n\n<div align="center">'))
        self.assertIn("\n# PDF to Markdown Layout Showcase\n", self.md)
        self.assertEqual(self.md.count("Layout Showcase"), 1)             # drop shadow dropped
        self.assertNotIn("LAYOUT SHOWCASE", self.md)                       # running header
        self.assertNotRegex(self.md, r"(?m)^Page \d+$")                     # page numbers

    def test_text_features(self):
        md = self.md
        self.assertIn("\n## 1. Text\n", md)
        self.assertIn("\n### 1.1 Paragraphs and emphasis\n", md)
        self.assertIn("**bold**, *italic* and ***both together***", md)
        self.assertIn(r"\*stars\*, \[brackets](parentheses), \<angle tags> and a \`backtick\`", md)
        self.assertIn("- Bullets become a Markdown list.\n- Each item stays on its own line.", md)
        self.assertIn("1. Numbered steps keep their numbers.\n2. Short lines stay separate.", md)
        self.assertIn("> **Key point**\n> A shaded box becomes a block quote", md)
        self.assertIn("approved the reconstruction of the east wing.", md)
        self.assertIn("so that each well-known label", md)
        self.assertIn("quietly joins the two halves back into one paragraph.", md)

    def test_tables_lists_and_code(self):
        md = self.md
        self.assertIn("| **Item** | **Description** | **Status** |", md)
        self.assertEqual(md.count("| **Item** | **Description** | **Status** |"), 1)
        self.assertIn("| Shelf A | Labels checked against the inventory register | Done |", md)
        self.assertIn("| Shelf U | Final check done | In progress |\n| Shelf V | Room locked | Waiting |", md)
        self.assertIn("| Place | Room and shelf, written as one string | East wing, shelf 3 |", md)
        self.assertIn("| **Room** | **Boxes** | **Condition** |\n|---|---|---|\n| North hall | 128 | Dry, labelled |", md)
        self.assertIn("| Basement | 212 | Damp corner; boxes moved to shelf 4 |\n| Annex | 37 | Good |", md)
        self.assertIn("| 1. Overview | 4. Storage rules |", md)
        self.assertIn("```\nBox {\n  code\n  place\n  items[]\n}\n```", md)

    def test_figure_and_columns(self):
        self.assertIn("![Figure 1. Boxes checked per week during the move.](sample_assets/figure_1_p05.png)",
                      self.md)
        self.assertTrue(self.res.assets["sample_assets/figure_1_p05.png"].startswith(b"\x89PNG"))
        order = [self.md.index(s) for s in ("LEFT-START", "RIGHT-START", "FULL-WIDTH")]
        self.assertEqual(order, sorted(order))

    def test_korean(self):
        md = self.md
        self.assertIn("\n## 5. 한국어 문서\n", md)
        self.assertIn("\n### 5.1 줄 끝에서 나뉜 낱말\n", md)
        self.assertIn("하나씩 차례로 맞추어 보았고", md)          # wrap at a word boundary: space kept
        self.assertIn("지하 창고로 옮겼습니다.", md)               # wrap inside a word: joined
        self.assertIn("창고관리PDF로 정했습니다.", md)              # Hangul-Latin identifier joined
        self.assertIn("① 상자 번호를 확인한다\n\n② 목록에 표시한다\n\n③ 창고로 옮긴다", md)
        self.assertIn("가. 큰 상자는 아래 칸에 둔다\n\n나. 작은 상자는 위 칸에 둔다", md)
        self.assertNotIn("```\n①", md)

    def test_hidden_text_vertical_table_and_mixed_heading(self):
        md = self.md
        self.assertIn("\n## 6. Overlaid text and vertical-rule tables\n", md)
        self.assertIn("Replacement text drawn on top of an opaque white box is kept", md)
        self.assertNotIn("DRAFT: obsolete placeholder", md)
        self.assertIn("| **Code** | **Qty** | **Item** | **Location** |\n|---|---|---|---|\n"
                      "| BX 401 | 2 | Cedar crate | North aisle |\n"
                      "| BX 402 | 5 | Map tube | East rack |\n"
                      "| BX 403 | 1 | Ledger binder | South vault |", md)
        self.assertIn("| **Group** | **Crate** | **Wing** | **Count** |\n|---|---|---|---|\n"
                      "| Priority | CR-01 | North | 12 |\n"
                      "| Standard | CR-02 | East | 24 |\n"
                      "|  | CR-03 | South | 18 |", md)

    def test_slide_style_boxes(self):
        md = self.md
        self.assertIn("\n## 7. Slide-style boxes\n", md)
        # word gaps without space characters become spaces; boxes are read one at a time;
        # short lines inside a box keep their line breaks
        expected = ("### 보관 규칙\n\n무거운 상자는 아래\n\n가벼운 상자는 위\n\n"
                    "### 운반 순서\n\n입구에서 먼\n\n칸부터 채운다\n\n"
                    "### 점검 주기\n\n매주 월요일\n\n표를 갱신한다\n")
        self.assertIn(expected, md)

    def test_more_tables_lists_and_code(self):
        md = self.md
        self.assertIn("\n## 8. More tables, lists and code\n", md)
        self.assertIn("| **Bay** | **Contents** | **Checked** |\n|---|---|---|\n"   # zebra, no lines
                      "| A1 | Archive boxes, sealed | Monday |\n", md)
        self.assertIn("| B2 | Spare crates, empty | Friday |", md)
        self.assertIn("| **Code** | **Meaning** | **Used for** |\n|---|---|---|\n"  # thin rectangles
                      "| LG | Ledger of deliveries | Audit |\n", md)
        self.assertIn("- Check every crate against the ledger before it leaves the bay, and note any "  # Symbol bullet
                      "difference in the margin of the delivery sheet.", md)
        self.assertIn("- Handbook: https://example.org/warehouse/handbook/receiving-and-dispatch-checklist", md)
        self.assertIn('```\nstorage/\n    bay_a1.csv\n    bay_a2.csv\n'                 # monospace
                      'count = rows("bay_a1.csv") + rows("bay_a2.csv")\n```', md)
        self.assertIn("\nL = w1 + w2 + w3, (1)\n", md)                              # display equation
        self.assertNotIn("| L = w1", md)
        self.assertIn("**01 Receive**\n\nCount the crates and sign the delivery sheet.\n\n"  # badges
                      "**02 Store**", md)
        self.assertEqual(self.res.stats["tables"], 7)

    def test_remove_images_mode(self):
        res = convert(self.pdf, Options(remove_images=True))
        self.assertNotIn("![", res.markdown)
        self.assertNotIn("data:image", res.markdown)
        self.assertEqual(res.assets, {})
        self.assertEqual(res.stats["images"], 0)
        self.assertEqual(res.stats["removed_images"], 1)
        self.assertIn("Figure 1. Boxes checked per week during the move.", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])


if __name__ == "__main__":
    unittest.main()
