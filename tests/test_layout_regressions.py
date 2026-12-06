# SPDX-License-Identifier: AGPL-3.0-or-later
import unittest

import pymupdf

from pdf2md import convert
from pdf2md.converter import _wrap_sep, spans_to_md, verify


class LayoutRegressions(unittest.TestCase):
    def test_numbered_margin_labels_survive_and_are_verified(self):
        with pymupdf.open() as doc:
            for i, specimen in enumerate((17, 18), 1):
                page = doc.new_page()
                page.insert_text((60, 100), f"Sheet summary for specimen {specimen}.")
                page.insert_text((60, 813), f"Specimen {specimen}")
                page.insert_text((500, 813), f"Page {i}")
            pdf = doc.tobytes()
        result = convert(pdf)
        self.assertIn("\nSpecimen 17\n", result.markdown)
        self.assertIn("\nSpecimen 18\n", result.markdown)
        self.assertNotIn("\nPage 1\n", result.markdown)
        self.assertTrue(result.stats["text_complete"], result.stats)
        damaged = result.markdown.replace("\nSpecimen 17\n", "\n")
        self.assertFalse(verify(pdf, damaged)["text_complete"])

    def test_literal_markdown_and_tags_are_preserved(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((60, 150), "Display [draft](review) **pending** \x60slot\x60 &copy; <sample>.")
            result = convert(doc.tobytes())
        for literal in (r"\[draft](review)", r"\*\*pending\*\*", "\\\x60slot\\\x60",
                        r"\&copy;", r"\<sample>"):
            self.assertIn(literal, result.markdown)
        self.assertTrue(result.stats["text_complete"], result.stats)

    def test_known_wraps_preserve_literal_spaces_and_soft_hyphens(self):
        self.assertEqual(_wrap_sep("기록은 Micro", "Archive로", True, mixed=True), "")
        self.assertEqual(_wrap_sep("기록은 Micro ", "Archive로", True, mixed=True), "")
        self.assertEqual(_wrap_sep("기록은 Micro", "Archive로", False, mixed=True), " ")
        lines = [{"spans": [{"text": text, "flags": 0, "font": "Helvetica"}]}
                 for text in ("The note records misidentifi\u00ad", "cation.")]
        self.assertEqual(spans_to_md(lines), "The note records misidentification.")

    def test_column_headings_and_endings_follow_column_reading_order(self):
        with pymupdf.open() as doc:
            page = doc.new_page(width=595, height=500)
            page.insert_text((50, 110), "Site notes", fontname="hebo")
            page.insert_text((300, 110), "Verification notes", fontname="hebo")
            page.insert_text((50, 145), "LEFT-ENTRY. The first inspection\nchecked the shipping room.")
            page.insert_text((300, 145), "RIGHT-ENTRY. The second inspection\nchecked the inventory.")
            page.insert_text((50, 200), "LEFT-EXIT. Site inspection complete.")
            page.insert_text((300, 200), "RIGHT-EXIT. Verification complete.")
            page.insert_text((50, 250), "FULL-WIDTH SUMMARY. The two inspections covered different areas.")
            result = convert(doc.tobytes())
        anchors = ("Site notes", "LEFT-ENTRY", "LEFT-EXIT", "Verification notes",
                   "RIGHT-ENTRY", "RIGHT-EXIT", "FULL-WIDTH SUMMARY")
        positions = [result.markdown.index(anchor) for anchor in anchors]
        self.assertEqual(positions, sorted(positions), result.markdown)

    def test_table_keeps_side_note_outside_and_only_merges_matching_headers(self):
        def draw_table(page, header, row):
            for x in (50, 160, 270):
                page.draw_line((x, 136), (x, 208))
            for y in (136, 172, 208):
                page.draw_line((50, y), (270, y))
            for number, cells in enumerate((header, row)):
                for x, text in zip((60, 170), cells):
                    page.insert_text((x, 156 + number * 36), text,
                                     fontname="hebo" if number == 0 else "helv")

        with pymupdf.open() as doc:
            page = doc.new_page(width=510, height=350)
            draw_table(page, ("Item", "Status"), ("Alpha", "OPEN"))
            page.insert_text((322, 192), "NOTE OUTSIDE")
            page = doc.new_page(width=510, height=350)
            draw_table(page, ("Item", "Status"), ("Beta", "DONE"))
            page = doc.new_page(width=510, height=350)
            draw_table(page, ("Case", "Owner"), ("Gamma", "LAB"))
            page = doc.new_page(width=510, height=350)
            draw_table(page, ("Case", "Owner"), ("Delta", "QA"))
            result = convert(doc.tobytes())
        self.assertIn("| Alpha | OPEN |", result.markdown)
        self.assertIn("| Beta | DONE |", result.markdown)
        self.assertIn("| Gamma | LAB |", result.markdown)
        self.assertIn("| Gamma | LAB |\n| Delta | QA |", result.markdown)
        self.assertIn("\nNOTE OUTSIDE\n", result.markdown)
        self.assertEqual(result.stats["tables"], 3, result.markdown)


if __name__ == "__main__":
    unittest.main()
