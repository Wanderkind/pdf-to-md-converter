# SPDX-License-Identifier: AGPL-3.0-or-later
"""Guards for the hairline-grid, zebra-band, rounded-card and monospace detectors: layouts
they must leave to the existing table finders, which already read them correctly.

All PDFs are synthetic with invented text.
"""
import os
import sys
import unittest

import pymupdf

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pdf2md import convert  # noqa: E402
from pdf2md.converter import _ruled_grids, _shaded_band_tables, _vertical_rule_tables  # noqa: E402

BLACK = (0, 0, 0)


def _pdf(draw, width=595, height=842):
    doc = pymupdf.open()
    draw(doc.new_page(width=width, height=height))
    return doc.tobytes()


class HairlineRectangleTables(unittest.TestCase):
    def test_word_processor_grid_drawn_as_per_cell_hairline_rectangles(self):
        # Every border is a filled 0.5pt rectangle, cut into one piece per cell where rules
        # cross (the way word processors export tables). It is one 3-column table.
        xs, ys = (60.0, 200.0, 360.0, 530.0), (100.0, 124.0, 157.0, 181.0, 214.0, 238.0)
        rows = (("Field", "Meaning", "Purpose"), ("Ledger", "Record of each delivery", "Audit trail"),
                ("Route", "Path between two depots", "Planning"), ("Slot", "Shelf position", "Lookup"),
                ("Seal", "Tamper strip on a crate", "Security"))

        def draw(p):
            p.draw_rect(pymupdf.Rect(xs[0], ys[0], xs[-1], ys[1]), color=None, fill=(0.85, 0.88, 0.92))
            for y in ys:                                   # horizontal rules, one piece per cell
                for x0, x1 in zip(xs, xs[1:]):
                    p.draw_rect(pymupdf.Rect(x0 + 0.5, y - 0.25, x1 - 0.5, y + 0.25), color=None, fill=BLACK)
            for x in xs:              # vertical rules: per row, a 4.2pt piece and then the rest
                for y0, y1 in zip(ys, ys[1:]):
                    p.draw_rect(pymupdf.Rect(x - 0.25, y0, x + 0.25, y0 + 4.2), color=None, fill=BLACK)
                    p.draw_rect(pymupdf.Rect(x - 0.25, y0 + 4.2, x + 0.25, y1), color=None, fill=BLACK)
            for r, vals in enumerate(rows):
                for c, v in enumerate(vals):
                    p.insert_text((xs[c] + 6, ys[r] + 16), v, fontname="hebo" if r == 0 else "helv", fontsize=9)
        pdf = _pdf(draw)
        page = pymupdf.open(stream=pdf)[0]
        # thin-rectangle pieces are a full grid, not a parts list of stacked row segments
        self.assertEqual(_vertical_rule_tables(page.get_drawings(), page.get_text("words"), []), [])
        res = convert(pdf)
        md = res.markdown
        self.assertEqual(res.stats["tables"], 1, md)
        self.assertIn("| Ledger | Record of each delivery | Audit trail |", md)
        self.assertIn("| Slot | Shelf position | Lookup |", md)
        self.assertIn("| **Field** | **Meaning** | **Purpose** |", md)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])


class MergedCellGrids(unittest.TestCase):
    def test_ruled_table_with_merged_first_column_keeps_every_value(self):
        # Stroked per-cell rules; the first column spans several rows, so some horizontal rules
        # skip it. Joining the rule pieces must not split the table into overlapping grids.
        xs = (90.0, 150.0, 210.0, 300.0, 360.0)
        groups = (("A-1001", 1), ("A-1002", 1), ("A-1003", 3), ("A-1004", 1), ("A-1005", 1),
                  ("A-1006", 2), ("A-1007", 1), ("A-1008", 1))        # first-column spans
        ys = [100.0 + i * 20 for i in range(sum(n for _, n in groups) + 1)]

        def draw(p):
            starts, k = set(), 0
            for _, n in groups:
                starts.add(k)
                k += n
            for r, y in enumerate(ys):
                first = r in starts or r == len(ys) - 1
                for c, (x0, x1) in enumerate(zip(xs, xs[1:])):
                    if c == 0 and not first:
                        continue
                    p.draw_line((x0, y), (x1, y), width=0.5)
            for x in xs:
                for y0, y1 in zip(ys, ys[1:]):
                    p.draw_line((x, y0), (x, y1), width=0.5)
            row = 0
            for label, n in groups:
                p.insert_text((xs[0] + 4, ys[row] + 14), label, fontsize=8)
                for i in range(n):
                    vals = (f"{10 + row}", f"0508{row:04d}", f"{row + 1:03d}")
                    for c, v in enumerate(vals, 1):
                        p.insert_text((xs[c] + 4, ys[row] + 14), v, fontsize=8)
                    row += 1
        pdf = _pdf(draw)
        grids = [b for b, _ in _ruled_grids(pymupdf.open(stream=pdf)[0].get_drawings())]
        for i, a in enumerate(grids):           # no two grids may claim the same cells
            for b in grids[i + 1:]:
                self.assertFalse(min(a[2], b[2]) - max(a[0], b[0]) > 2 and min(a[3], b[3]) - max(a[1], b[1]) > 2,
                                 (a, b))
        res = convert(pdf)
        md = res.markdown
        for label, _ in groups:
            self.assertIn(label, md)
        for row in range(len(ys) - 1):
            self.assertIn(f"0508{row:04d}", md)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])
        self.assertEqual(res.stats["extra"], {}, md)


class ZebraDetectorYields(unittest.TestCase):
    def _zebra(self, p):
        xs, y0, h = (60.0, 200.0, 380.0, 530.0), 100.0, 22.0
        rows = (("Item", "Check", "Result"), ("Crate", "Weight", "Pass"), ("Tube", "Length", "Pass"),
                ("Binder", "Count", "Hold"), ("Box", "Seal", "Pass"))
        for c in range(3):
            p.draw_rect(pymupdf.Rect(xs[c], y0, xs[c + 1], y0 + h), color=None, fill=(0.1, 0.2, 0.3))
        for r in range(1, len(rows)):
            if r % 2 == 0:
                p.draw_rect(pymupdf.Rect(xs[0], y0 + r * h, xs[-1], y0 + (r + 1) * h), color=None,
                            fill=(0.93, 0.95, 0.97))
        for r, vals in enumerate(rows):
            for c, v in enumerate(vals):
                p.insert_text((xs[c] + 6, y0 + r * h + 15), v, fontsize=9,
                              color=(1, 1, 1) if r == 0 else BLACK)
        return (xs[0], y0, xs[-1], y0 + len(rows) * h)

    def test_yields_to_one_whole_table_from_the_finder_but_not_to_fragments(self):
        doc = pymupdf.open()
        p = doc.new_page()
        box = self._zebra(p)
        args = (p, p.get_drawings(), p.get_text("words"), [])
        self.assertTrue(_shaded_band_tables(*args))                         # nothing found: claims it
        self.assertEqual(_shaded_band_tables(*args, finder=[box]), [])      # read whole: yields
        top = (box[0], box[1] - 30, box[2], box[3])                         # a table starting above
        self.assertEqual(_shaded_band_tables(*args, finder=[top]), [])
        pieces = [(box[0], box[1], box[2], box[1] + 40), (box[0], box[1] + 50, box[2], box[3])]
        self.assertTrue(_shaded_band_tables(*args, finder=pieces))          # fragments: claims it
        header = (box[0], box[1], box[2], box[1] + 22)
        self.assertTrue(_shaded_band_tables(*args, finder=[header]))        # header row only: claims it

    def test_shaded_rows_inside_vertical_rules_are_a_ruled_table(self):
        doc = pymupdf.open()
        p = doc.new_page()
        box = self._zebra(p)
        for x in (200.0, 380.0):
            p.draw_line((x, box[1]), (x, box[3]), width=0.5)
        self.assertEqual(_shaded_band_tables(p, p.get_drawings(), p.get_text("words"), []), [])


class MonospaceStrings(unittest.TestCase):
    def test_separate_monospace_sentences_are_text_not_one_code_block(self):
        lines = ("Display: [label](target) stays literal.", "Tag sample: <crate> raw text </crate>.",
                 "#plain_heading with a leading hash.")

        def draw(p):
            p.insert_text((60, 80), "Printed strings", fontname="hebo", fontsize=12)
            for i, t in enumerate(lines):
                p.insert_text((60, 120 + i * 36), t, fontname="cour", fontsize=10)
            for i in range(6):
                p.insert_text((60, 260 + i * 14), "Body text in a proportional font sets the body size.",
                              fontsize=10)
        res = convert(_pdf(draw))
        self.assertNotIn("```", res.markdown)
        self.assertIn("\\<crate>", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])

    def test_code_block_with_tags_counts_as_complete(self):
        def draw(p):
            for i in range(6):
                p.insert_text((60, 200 + i * 14), "Body text in a proportional font sets the body size.",
                              fontsize=10)
            for i, t in enumerate(("<route id=\"r1\">", "  <stop name=\"depot\"/>", "</route>")):
                p.insert_text((60, 110 + i * 12), t, fontname="cour", fontsize=10)
        res = convert(_pdf(draw))
        self.assertIn("```", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])


if __name__ == "__main__":
    unittest.main()
