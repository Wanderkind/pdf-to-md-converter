# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tables without vertical rules: "three-line" tables and shaded bands.

PyMuPDF's own table finder misses these in some versions (the web app's 1.28.2 finds none
of them), so the converter also looks for text bounded by horizontal rules and split into
columns by white space. These tests must pass on every supported PyMuPDF version. All text
is invented.
"""
import os
import sys
import unittest

import pymupdf

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pdf2md import convert  # noqa: E402

L, R = 60, 520
COLS = (66, 200, 390)


def _pdf(draw):
    doc = pymupdf.open()
    draw(doc.new_page())
    return doc.tobytes()


def _t(page, x, y, s, font="helv", size=9):
    page.insert_text((x, y), s, fontname=font, fontsize=size)


def three_line_table(page, rows, rules=(110, 130, None)):
    """Top rule, rule under the header, bottom rule; rows may hold wrapped lines."""
    _t(page, L, 90, "Results of the storage survey are listed below.", size=10)
    for x, s in zip(COLS, ("Room", "Boxes counted", "Condition")):
        _t(page, x, 124, s, "hebo")
    y = 146
    for row in rows:
        for x, s in zip(COLS, row):
            if s:
                _t(page, x, y, s)
        y += 15
    bottom = rules[2] or y - 6
    for ry, w in ((rules[0], 1.0), (rules[1], 0.5), (bottom, 1.0)):
        page.draw_line((L, ry), (R, ry), width=w)
    _t(page, L, bottom + 20, "The survey was repeated a week later with the same result.", size=10)


class ThreeLineTables(unittest.TestCase):
    def test_rows_and_wrapped_cells(self):
        md = convert(_pdf(lambda p: three_line_table(p, [
            ("North hall", "128", "Dry, labelled"), ("East wing", "64", "Two boxes damaged"),
            ("Basement", "212", "Damp corner; boxes"), ("", "", "moved to shelf 4"),
            ("Annex", "37", "Good")]))).markdown
        self.assertIn("| **Room** | **Boxes counted** | **Condition** |\n|---|---|---|\n"
                      "| North hall | 128 | Dry, labelled |\n| East wing | 64 | Two boxes damaged |\n"
                      "| Basement | 212 | Damp corner; boxes moved to shelf 4 |\n| Annex | 37 | Good |", md)
        self.assertIn("Results of the storage survey are listed below.", md)
        self.assertIn("\n\nThe survey was repeated a week later", md)

    def test_wrapped_first_column_continues_its_row(self):
        md = convert(_pdf(lambda p: three_line_table(p, [
            ("North hall", "128", "Dry"), ("East wing and", "64", "Damaged"), ("old annex", "", ""),
            ("Basement", "212", "Damp")]))).markdown
        self.assertIn("| East wing and old annex | 64 | Damaged |\n| Basement | 212 | Damp |", md)


    def test_below_another_table_with_the_same_edges(self):
        def draw(page):
            # a fully ruled grid first, ending just above the three-line table
            for y in (40, 60, 80):
                page.draw_line((L, y), (R, y), width=0.6)
            for x in (L, 190, 380, R):
                page.draw_line((x, 40), (x, 80), width=0.6)
            for x, s in zip(COLS, ("Code", "Owner", "Status")):
                _t(page, x, 54, s, "hebo")
            for x, s in zip(COLS, ("BX-1", "Store", "Open")):
                _t(page, x, 74, s)
            three_line_table(page, [("North hall", "128", "Dry"), ("Annex", "37", "Good")])
        md = convert(_pdf(draw)).markdown
        self.assertIn("| BX-1 | Store | Open |", md)
        self.assertIn("| **Room** | **Boxes counted** | **Condition** |\n|---|---|---|\n"
                      "| North hall | 128 | Dry |\n| Annex | 37 | Good |", md)


class NotTables(unittest.TestCase):
    def test_paragraphs_between_rules_stay_paragraphs(self):
        def draw(page):
            text = ("The storage survey covered every room of the building and was repeated a week "
                    "later, with the same result in each room that was checked.")
            for i, y in enumerate((110, 170, 230)):
                page.draw_line((L, y), (R, y), width=0.6)
                page.insert_textbox(pymupdf.Rect(L, y + 6, R, y + 56), text, fontname="helv", fontsize=10)
        md = convert(_pdf(draw)).markdown
        self.assertNotIn("|", md)

    def test_two_text_columns_between_rules_are_not_a_table(self):
        def draw(page):
            for y in (100, 300):
                page.draw_line((L, y), (R, y), width=0.6)
            left = "The first visit documented changes in the storage room and the lobby of the old hall."
            right = "The second visit checked the inventory against the original shelf labels in the annex."
            page.insert_textbox(pymupdf.Rect(L, 110, 280, 290), left, fontname="helv", fontsize=10)
            page.insert_textbox(pymupdf.Rect(300, 110, R, 290), right, fontname="helv", fontsize=10)
        md = convert(_pdf(draw)).markdown
        self.assertNotIn("|", md)


if __name__ == "__main__":
    unittest.main()
