# SPDX-License-Identifier: AGPL-3.0-or-later
import base64
import io
import os
import sys
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from pdf2md import Options, convert  # noqa: E402
from sample_pdf import build  # noqa: E402


class SampleConversion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pdf = build()
        cls.res = convert(cls.pdf, Options(asset_dir="sample_assets"))
        cls.md = cls.res.markdown

    def test_text_is_complete(self):
        s = self.res.stats
        self.assertTrue(s["text_complete"], s["missing"])
        self.assertEqual(s["extra"], {})

    def test_running_header_and_page_numbers_removed(self):
        self.assertNotIn("SAMPLE | LAYOUT TEST", self.md)
        self.assertNotRegex(self.md, r"(?m)^Page \d+$")

    def test_cover_is_centred_with_one_title(self):
        self.assertIn('<div align="center">', self.md)
        self.assertIn("# Layout Preservation Test", self.md)
        self.assertIn("**SAMPLE**", self.md)
        self.assertEqual(self.md.count("\n# "), 1)

    def test_heading_levels(self):
        self.assertIn("\n## 1. Introduction\n", self.md)
        self.assertIn("\n### 1.1 Purpose of the sample\n", self.md)

    def test_bullets(self):
        self.assertIn("- First bullet item about tables.\n- Second bullet item", self.md)

    def test_callout(self):
        self.assertIn("> **Key rule**\n> A call-out box becomes a block quote", self.md)

    def test_paragraph_joined_across_pages(self):
        self.assertIn("the converter has to join it back into a single paragraph.", self.md)

    def test_table(self):
        self.assertIn("| **Feature** | **Example** | **Markdown result** |\n|---|---|---|", self.md)
        self.assertIn("| Table | Grid with header | Pipe table |", self.md)

    def test_code_block_keeps_indentation(self):
        self.assertIn("```\nRecord {\n  id\n  name\n  values[]\n}\n```", self.md)

    def test_image_asset_with_caption_alt(self):
        self.assertIn("![Figure 1. A solid blue test image.](sample_assets/figure_1_p03.png)", self.md)
        self.assertEqual(list(self.res.assets), ["sample_assets/figure_1_p03.png"])
        z = zipfile.ZipFile(io.BytesIO(self.res.to_zip("sample.md")))
        self.assertEqual(sorted(z.namelist()), ["sample.md", "sample_assets/figure_1_p03.png"])

    def test_embedded_images(self):
        res = convert(self.pdf, Options(embed_images=True, page_markers=False))
        self.assertEqual(res.assets, {})
        self.assertNotIn("<!-- Page", res.markdown)
        data = res.markdown.split("](data:image/png;base64,")[1].split(")")[0]
        self.assertTrue(base64.b64decode(data).startswith(b"\x89PNG"))

    def test_page_starts_locate_rendered_content_with_or_without_comments(self):
        for markers in (True, False):
            with self.subTest(page_markers=markers):
                res = convert(self.pdf, Options(page_markers=markers))
                lines = res.markdown.split("\n")
                self.assertEqual(lines[res.page_starts[2]], "## 1. Introduction")
                self.assertEqual("<!-- Page 2 -->" in res.markdown, markers)


class BoxesAndCode(unittest.TestCase):
    @staticmethod
    def _pdf(fill, lines, font="helv"):
        import pymupdf
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((60, 80), "An ordinary paragraph in the body font of this page.", fontname="helv",
                         fontsize=10)
        page.insert_text((60, 95), "A second ordinary line keeps the body font the most common one.",
                         fontname="helv", fontsize=10)
        if fill is not None:
            page.draw_rect(pymupdf.Rect(60, 110, 500, 180), color=None, fill=fill)
        for i, s in enumerate(lines):
            page.insert_text((70, 130 + i * 12), s, fontname=font, fontsize=9, color=(0.2, 0.2, 0.5))
        return doc.tobytes()

    def test_tinted_box_is_a_callout_but_white_box_is_not(self):
        lines = ["Remember to label every box before it leaves the room."]
        self.assertIn("> Remember to label", convert(self._pdf((0.94, 0.92, 0.86), lines)).markdown)
        self.assertNotIn("> Remember", convert(self._pdf((1, 1, 1), lines)).markdown)

    def test_short_lines_in_another_font_are_code_but_items_and_korean_are_not(self):
        self.assertIn("```\nBox {\n", convert(self._pdf(None, ["Box {", "  code", "}"], "cour")).markdown)
        md = convert(self._pdf(None, ["① 상자를 연다", "② 목록을 쓴다", "③ 옮긴다"], "korea")).markdown
        self.assertNotIn("```", md)
        self.assertIn("① 상자를 연다\n\n② 목록을 쓴다", md)


if __name__ == "__main__":
    unittest.main()
