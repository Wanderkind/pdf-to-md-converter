# SPDX-License-Identifier: AGPL-3.0-or-later
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from pdf2md import convert  # noqa: E402
from pdf2md.converter import _wrap_sep, map_symbol_font  # noqa: E402
from korean_pdf import build  # noqa: E402


class KoreanConversion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = convert(build())
        cls.md = cls.res.markdown

    def test_text_is_complete(self):
        self.assertTrue(self.res.stats["text_complete"], self.res.stats["missing"])
        self.assertEqual(self.res.stats["extra"], {})

    def test_shadowed_title_once_and_no_cover(self):
        self.assertEqual(self.md.count("주간 소식지 예시"), 1)
        self.assertIn("\n# 주간 소식지 예시\n", self.md)
        self.assertNotIn("<div", self.md)

    def test_non_bold_headings(self):
        self.assertIn("\n## 봄 소식\n", self.md)
        self.assertIn("\n## 여름 소식\n", self.md)

    def test_separate_line_blocks_form_one_paragraph(self):
        self.assertIn("둘러보았습니다. 갓 구운 빵과 손수 기른 채소를", self.md)

    def test_word_wrapped_inside_a_word_is_rejoined(self):
        self.assertIn("줄을 서서 기다리고 있었습니다.", self.md)

    def test_paragraph_continues_across_page_break(self):
        self.assertIn("자연스럽게 이어지는 문장으로 끝납니다.", self.md)

    def test_items_stay_on_separate_lines(self):
        self.assertIn("① 사과\n\n② 배\n\n③ 당근\n\n④ 귤", self.md)

    def test_running_footer_removed(self):
        self.assertNotIn("- 1 -", self.md)


class Helpers(unittest.TestCase):
    def test_wrap_separator(self):
        self.assertEqual(_wrap_sep("기다리", "고 있었다", True), "")       # broken inside a word
        self.assertEqual(_wrap_sep("기다리", "고 있었다", False), " ")     # not a full-width wrap
        self.assertEqual(_wrap_sep("구운 ", "빵과", True), "")             # space already there
        self.assertEqual(_wrap_sep("plain", "text", True), " ")
        self.assertEqual(_wrap_sep("well-", "known", True), "")

    def test_symbol_fonts(self):
        self.assertEqual(map_symbol_font("Wingdings-Regular", "\xab"), "★")
        self.assertEqual(map_symbol_font("Wingdings", "\xfc"), "✓")
        self.assertEqual(map_symbol_font("ABCDEF+Symbol", "a"), "α")
        self.assertEqual(map_symbol_font("SymbolMT", "•"), "•")           # already Unicode
        self.assertEqual(map_symbol_font("Wingdings2", "\xab"), "\xab")     # different table
        self.assertEqual(map_symbol_font("Arial", "\xab"), "\xab")


if __name__ == "__main__":
    unittest.main()
