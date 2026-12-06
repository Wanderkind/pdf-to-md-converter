# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for hidden-text removal, vertical-rules-only tables, span gaps,
inline mixed-size headings, spacing-modifier warnings, and --no-images mode.

All PDFs are synthetic with invented text.
"""
import os
import sys
import tempfile
import unittest

import pymupdf

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pdf2md import Options, convert  # noqa: E402
from pdf2md.__main__ import main as cli_main  # noqa: E402


def _pdf(draw):
    doc = pymupdf.open()
    draw(doc.new_page(width=595, height=842))
    return doc.tobytes()


class HiddenText(unittest.TestCase):
    def test_text_under_later_opaque_box_is_removed_and_counted(self):
        def draw(p):
            p.draw_rect(p.rect, color=None, fill=(1, 1, 1))
            p.insert_text((60, 100), "Original hidden paragraph that was replaced.", fontsize=10)
            p.draw_rect(pymupdf.Rect(55, 86, 360, 108), color=None, fill=(1, 1, 1), fill_opacity=1.0)
            p.insert_text((60, 100), "Visible replacement paragraph on top.", fontsize=10)
        res = convert(_pdf(draw))
        self.assertIn("Visible replacement paragraph on top.", res.markdown)
        self.assertNotIn("Original hidden", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])
        self.assertEqual(res.stats["hidden_words"], 6)
        self.assertEqual(res.stats["hidden_pages"], 1)
        # reported once through the stats, not repeated as a warning
        self.assertEqual(res.warnings, [])

    def test_partial_line_coverage_drops_only_covered_part(self):
        def draw(p):
            p.insert_text((60, 100), "KeepLeft", fontsize=10)
            p.insert_text((160, 100), "HideRight", fontsize=10)
            p.draw_rect(pymupdf.Rect(150, 86, 260, 108), color=None, fill=(1, 1, 1))
            p.insert_text((160, 100), "ShowRight", fontsize=10)
        res = convert(_pdf(draw))
        self.assertIn("KeepLeft", res.markdown)
        self.assertIn("ShowRight", res.markdown)
        self.assertNotIn("HideRight", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])

    def test_invisible_ocr_layer_over_a_scan_is_kept(self):
        # A scanned page: the page image, then the OCR text in invisible rendering mode.
        def draw(p):
            pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 80), False)
            pix.clear_with(235)
            p.insert_image(p.rect, pixmap=pix)
            p.insert_text((60, 100), "Searchable words from the scan.", fontsize=10, render_mode=3)
            p.insert_text((60, 116), "Second recognised line.", fontsize=10, render_mode=3)
        res = convert(_pdf(draw), Options(remove_images=True))
        self.assertIn("Searchable words from the scan.", res.markdown)
        self.assertIn("Second recognised line.", res.markdown)
        self.assertEqual(res.stats["hidden_words"], 0)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])

    def test_invisible_text_under_a_later_box_is_still_hidden(self):
        def draw(p):
            p.insert_text((60, 100), "Covered invisible words.", fontsize=10, render_mode=3)
            p.draw_rect(pymupdf.Rect(55, 86, 360, 108), color=None, fill=(1, 1, 1))
            p.insert_text((60, 100), "Replacement on top.", fontsize=10)
        res = convert(_pdf(draw))
        self.assertIn("Replacement on top.", res.markdown)
        self.assertNotIn("Covered invisible", res.markdown)
        self.assertEqual(res.stats["hidden_words"], 3)

    def test_box_painted_before_any_text_hides_nothing(self):
        # Opaque boxes drawn ahead of all text (page backgrounds, panels) cannot cover it.
        def draw(p):
            p.draw_rect(pymupdf.Rect(40, 60, 555, 400), color=None, fill=(0.2, 0.3, 0.5))
            p.draw_rect(pymupdf.Rect(55, 86, 360, 108), color=None, fill=(1, 1, 1))
            p.insert_text((60, 100), "Text on stacked panels.", fontsize=10)
        res = convert(_pdf(draw))
        self.assertIn("Text on stacked panels.", res.markdown)
        self.assertEqual(res.stats["hidden_words"], 0)

    def test_negative_callout_and_shaded_cells_keep_text(self):
        def draw(p):
            # Call-out box painted before its text
            p.draw_rect(pymupdf.Rect(60, 80, 500, 140), color=None, fill=(0.95, 0.92, 0.85))
            p.insert_text((70, 105), "Important note inside a shaded box.", fontsize=10)
            # Shaded table cell painted before its text
            p.draw_rect(pymupdf.Rect(60, 180, 500, 204), color=None, fill=(0.9, 0.93, 0.96))
            for y in (180, 204, 228):
                p.draw_line((60, y), (500, y), width=0.6)
            for x in (60, 220, 500):
                p.draw_line((x, 180), (x, 228), width=0.6)
            p.insert_text((70, 196), "Code", fontname="hebo", fontsize=10)
            p.insert_text((230, 196), "Label", fontname="hebo", fontsize=10)
            p.insert_text((70, 220), "A-1", fontsize=10)
            p.insert_text((230, 220), "Shaded cell survived", fontsize=10)
        res = convert(_pdf(draw))
        self.assertIn("Important note inside a shaded box.", res.markdown)
        self.assertIn("Shaded cell survived", res.markdown)
        self.assertEqual(res.stats["hidden_words"], 0)
        self.assertEqual(res.warnings, [])

    def test_negative_semitransparent_highlight_and_partial_overlap_keep_text(self):
        def draw(p):
            p.insert_text((60, 100), "Highlighted sentence stays visible.", fontsize=10)
            p.draw_rect(pymupdf.Rect(55, 86, 300, 108), color=None, fill=(1, 1, 0), fill_opacity=0.35)
            p.insert_text((60, 140), "HalfCoveredWord stays visible.", fontsize=10)
            # Only covers the top half vertically: no character is fully covered
            p.draw_rect(pymupdf.Rect(55, 126, 200, 134), color=None, fill=(1, 1, 1), fill_opacity=1.0)
            # White box over empty space
            p.draw_rect(pymupdf.Rect(60, 300, 300, 360), color=None, fill=(1, 1, 1), fill_opacity=1.0)
        res = convert(_pdf(draw))
        self.assertIn("Highlighted sentence stays visible.", res.markdown)
        self.assertIn("HalfCoveredWord stays visible.", res.markdown)
        self.assertEqual(res.stats["hidden_words"], 0)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])


class VerticalRulesTables(unittest.TestCase):
    def test_stacked_vertical_segments_form_one_table(self):
        cols = [40, 80, 160, 260, 380, 500]
        rows = [
            ("No", "Code", "German", "English", "Note"),
            ("01", "100 200", "KISTE", "CRATE", "Top"),
            ("02", "100 201", "REGAL", "SHELF", "Flat"),
            ("03", "100 202", "MAPPE", "FOLDER", "Blue"),
        ]

        def draw(p):
            y0 = 120
            h = 12
            # One horizontal rule under the header only
            p.draw_line((cols[0], y0 + h), (cols[-1], y0 + h), width=0.6)
            for ri, row in enumerate(rows):
                top = y0 + ri * h
                bot = top + h
                for x in cols:
                    p.draw_line((x, top), (x, bot), width=0.5)
                for ci, val in enumerate(row):
                    p.insert_text((cols[ci] + 4, top + 9), val, fontsize=8)

        res = convert(_pdf(draw))
        self.assertEqual(res.stats["tables"], 1, res.markdown)
        self.assertIn("| **No** | **Code** | **German** | **English** | **Note** |", res.markdown)
        self.assertIn("| 01 | 100 200 | KISTE | CRATE | Top |", res.markdown)
        self.assertIn("| 03 | 100 202 | MAPPE | FOLDER | Blue |", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])

    def test_negative_two_columns_with_single_vertical_divider_is_not_a_table(self):
        def draw(p):
            p.draw_line((297, 80), (297, 300), width=0.6)
            left = "The first column contains ordinary prose describing the inspection procedure in detail."
            right = "The second column continues with separate notes about the equipment layout."
            p.insert_textbox(pymupdf.Rect(50, 90, 280, 280), left, fontsize=10)
            p.insert_textbox(pymupdf.Rect(315, 90, 545, 280), right, fontsize=10)
        res = convert(_pdf(draw))
        self.assertEqual(res.stats["tables"], 0, res.markdown)
        self.assertNotIn("|", res.markdown)


class SpanGapsAndHeadings(unittest.TestCase):
    def test_separated_spans_join_with_space_and_touching_spans_stay_joined(self):
        def draw(p):
            # Separated spans on one baseline (gap > 1.5pt)
            p.insert_text((60, 100), "ALPHA", fontsize=10)
            p.insert_text((110, 100), "BETA", fontsize=10)
            # Touching spans changing style mid-word
            x = 60
            p.insert_text((x, 130), "re", fontname="hebo", fontsize=10)
            x += pymupdf.get_text_length("re", fontname="hebo", fontsize=10)
            p.insert_text((x, 130), "build", fontname="helv", fontsize=10)
        res = convert(_pdf(draw))
        self.assertIn("ALPHA BETA", res.markdown)
        self.assertIn("**re**build", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])

    def test_same_baseline_mixed_size_heading_merges(self):
        def draw(p):
            p.insert_text((60, 100), "04", fontname="hebo", fontsize=20)
            x2 = 60 + pymupdf.get_text_length("04", fontname="hebo", fontsize=20) + 4
            p.insert_text((x2, 100), "- 9001 4400", fontname="hebo", fontsize=14)
            p.insert_text((60, 140), "Body paragraph text in normal size so the heading sizes stand out.", fontsize=10)
        res = convert(_pdf(draw))
        self.assertIn("# 04 - 9001 4400", res.markdown)
        self.assertEqual(res.markdown.count("# "), 1, res.markdown)

    def test_spacing_modifier_character_warns_without_guessing(self):
        def draw(p):
            p.insert_htmlbox(pymupdf.Rect(60, 80, 400, 140),
                             "<p style='font-family:sans-serif;font-size:10px'>"
                             "Sample word with bad glyph: test&#x02db;ing.</p>")
        res = convert(_pdf(draw))
        self.assertIn("test\u02dbing", res.markdown)
        self.assertTrue(any("spacing modifier" in w for w in res.warnings), res.warnings)


class RemoveImages(unittest.TestCase):
    @staticmethod
    def _pdf_with_image():
        # Render a tiny 20x20 PNG with PyMuPDF
        img_doc = pymupdf.open()
        ip = img_doc.new_page(width=40, height=40)
        ip.draw_rect(ip.rect, color=None, fill=(0.2, 0.4, 0.7))
        png = ip.get_pixmap().tobytes("png")

        doc = pymupdf.open()
        p = doc.new_page()
        p.insert_text((60, 80), "Paragraph before the figure.", fontsize=10)
        p.insert_image(pymupdf.Rect(60, 100, 160, 200), stream=png)
        p.insert_text((60, 220), "Figure 1. Sample diagram caption.", fontname="heit", fontsize=9)
        p.insert_text((60, 250), "Paragraph after the figure.", fontsize=10)
        return doc.tobytes()

    def test_remove_images_omits_links_and_keeps_captions(self):
        pdf = self._pdf_with_image()
        res = convert(pdf, Options(remove_images=True))
        self.assertNotIn("![", res.markdown)
        self.assertNotIn("data:image", res.markdown)
        self.assertEqual(res.assets, {})
        self.assertEqual(res.stats["images"], 0)
        self.assertEqual(res.stats["removed_images"], 1)
        self.assertIn("Paragraph before the figure.", res.markdown)
        self.assertIn("Figure 1. Sample diagram caption.", res.markdown)
        self.assertIn("Paragraph after the figure.", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])

    def test_embed_and_remove_images_mutually_exclusive(self):
        with self.assertRaises(ValueError):
            Options(embed_images=True, remove_images=True)

    def test_cli_no_images_flag(self):
        pdf = self._pdf_with_image()
        with tempfile.TemporaryDirectory() as td:
            in_path = os.path.join(td, "in.pdf")
            out_path = os.path.join(td, "out.md")
            with open(in_path, "wb") as f:
                f.write(pdf)
            rc = cli_main([in_path, "-o", out_path, "--no-images"])
            self.assertEqual(rc, 0)
            with open(out_path, encoding="utf-8") as f:
                md = f.read()
            self.assertNotIn("![", md)
            self.assertIn("Figure 1. Sample diagram caption.", md)
            with self.assertRaises(SystemExit):
                cli_main([in_path, "--no-images", "--embed-images"])


class OpenSidedTablesAndNoticeLayouts(unittest.TestCase):
    def test_open_sided_table_with_rowspans_and_shaded_header(self):
        # 4 columns with only 3 internal vertical rules, no outer left/right borders,
        # grey shaded non-bold header row, thick top/header/bottom rules, and rowspans in col 0.
        xs = [80, 150, 280, 390, 470]
        ys = [200, 230, 250, 270, 290, 310, 330, 350]  # header + 6 rows (1 + 2 + 3)

        def draw(p):
            # Shaded header cells (non-white fill, regular font)
            for i in range(4):
                p.draw_rect(pymupdf.Rect(xs[i], ys[0], xs[i + 1], ys[1]),
                            color=None, fill=(0.85, 0.85, 0.85))
            # Internal vertical lines only (no outer left/right borders)
            for x in xs[1:-1]:
                p.draw_line((x, ys[0]), (x, ys[-1]), width=0.3)
            # Full-width horizontal lines: top, header, after row 1, after row 3, bottom
            for y, w in ((ys[0], 1.6), (ys[1], 1.6), (ys[2], 0.3), (ys[4], 0.3), (ys[7], 1.6)):
                p.draw_line((xs[0], y), (xs[-1], y), width=w)
            # Partial horizontal lines (col 0 vertically merged across rows 2-3 and 4-6)
            for y in (ys[3], ys[5], ys[6]):
                p.draw_line((xs[1], y), (xs[-1], y), width=0.3)
            # Header text (non-bold)
            for i, h in enumerate(("Tier", "Team", "City", "Award")):
                p.insert_text((xs[i] + 10, ys[0] + 19), h, fontsize=10)
            # Row 1 (single row)
            for i, v in enumerate(("Gold", "Alpha", "Rome", "500")):
                p.insert_text((xs[i] + 10, ys[1] + 14), v, fontsize=10)
            # Rows 2-3 (rowspan=2 in col 0, label vertically centred on the border)
            p.insert_text((xs[0] + 10, ys[3] + 3), "Silver", fontsize=10)
            for ri, vals in ((2, ("Beta", "Oslo", "300")), (3, ("Gamma", "Lima", "300"))):
                for ci, v in enumerate(vals, 1):
                    p.insert_text((xs[ci] + 10, ys[ri] + 14), v, fontsize=10)
            # Rows 4-6 (rowspan=3 in col 0, label vertically centred in middle row)
            p.insert_text((xs[0] + 10, ys[5] + 14), "Bronze", fontsize=10)
            for ri, vals in ((4, ("Delta", "Bern", "100")),
                             (5, ("Epsilon", "Cork", "100")),
                             (6, ("Zeta", "Lyon", "100"))):
                for ci, v in enumerate(vals, 1):
                    p.insert_text((xs[ci] + 10, ys[ri] + 14), v, fontsize=10)

        res = convert(_pdf(draw))
        self.assertEqual(res.stats["tables"], 1, res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])
        self.assertEqual(res.stats["extra"], {})
        expected = (
            "| **Tier** | **Team** | **City** | **Award** |\n"
            "|---|---|---|---|\n"
            "| Gold | Alpha | Rome | 500 |\n"
            "| Silver | Beta | Oslo | 300 |\n"
            "|  | Gamma | Lima | 300 |\n"
            "| Bronze | Delta | Bern | 100 |\n"
            "|  | Epsilon | Cork | 100 |\n"
            "|  | Zeta | Lyon | 100 |"
        )
        self.assertIn(expected, res.markdown)

    def test_white_line_background_polygons_do_not_create_tables_or_hide_text(self):
        def draw(p):
            for i, line in enumerate(("First notice line.", "Second notice line.", "Third notice line.")):
                y0, y1 = 100 + i * 20, 118 + i * 20
                sh = p.new_shape()
                sh.draw_polyline([(80, y0), (80, y1), (500, y1), (500, y0)])
                sh.finish(fill=(1, 1, 1), color=None, closePath=True)
                sh.commit()
                p.insert_text((90, y0 + 13), line, fontsize=11)
        res = convert(_pdf(draw))
        self.assertEqual(res.stats["tables"], 0, res.markdown)
        self.assertEqual(res.stats["hidden_words"], 0)
        self.assertTrue(res.stats["text_complete"])

    def test_single_page_headings_and_bottom_signature(self):
        def draw(p):
            p.insert_text((120, 100), "Annual Program Announcement", fontsize=15)
            p.insert_text((80, 150), "This single-page notice lists the schedule and guidelines for applicants.", fontsize=11)
            p.insert_text((80, 200), "Key Dates", fontsize=13.5)
            p.insert_text((80, 230), "Applications close on the final Friday of the month.", fontsize=11)
            # Large standalone issuer signature at the very bottom of the page
            p.insert_text((200, 720), "Office Director", fontsize=24)
        res = convert(_pdf(draw))
        self.assertIn("\n# Annual Program Announcement\n", res.markdown)
        self.assertIn("\n## Key Dates\n", res.markdown)
        self.assertIn("\n**Office Director**\n", res.markdown)
        self.assertNotIn("# Office Director", res.markdown)
        self.assertTrue(res.stats["text_complete"])

    def test_centred_wrapped_paragraph_merges_across_blocks(self):
        def draw(p):
            # Full-width centred line followed directly by a centred continuation line
            line1 = "The review panel carefully examined every submitted proposal and prepared a com-"
            w1 = pymupdf.get_text_length(line1, fontname="helv", fontsize=11)
            x1 = (595 - w1) / 2
            p.insert_text((x1, 150), line1, fontsize=11)
            line2 = "plete summary of the selected projects."
            w2 = pymupdf.get_text_length(line2, fontname="helv", fontsize=11)
            x2 = (595 - w2) / 2
            p.insert_text((x2, 165), line2, fontsize=11)
            p.insert_text((60, 220), "The complete record is archived in the main office.", fontsize=11)
        res = convert(_pdf(draw))
        self.assertIn("prepared a complete summary of the selected projects.", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])

    def test_hanging_indent_references_are_not_merged_as_centred(self):
        # On a 612pt page, a hanging-indented continuation line (x≈73..538) and the next
        # reference (x≈59..552) both have midpoints near 306pt; they must stay separate.
        doc = pymupdf.open()
        p = doc.new_page(width=612, height=792)
        p.insert_text((59, 100), "[1] Park, H. (2024). Archive indexing methods for regional catalogues.", fontsize=10)
        cont = "Proceedings of the Storage Workshop, pages 10-18. https://example.org/rec/2024-01/"
        stretch = (538 - 73) / pymupdf.get_text_length(cont, fontname="helv", fontsize=10)
        p.insert_text((73, 114), cont, fontsize=10, morph=(pymupdf.Point(73, 114), pymupdf.Matrix(stretch, 1)))
        ref2 = "[2] Novak, M. (2025). Comparative study of shelf numbering systems across districts."
        stretch2 = (552 - 59) / pymupdf.get_text_length(ref2, fontname="helv", fontsize=10)
        p.insert_text((59, 128), ref2, fontsize=10, morph=(pymupdf.Point(59, 128), pymupdf.Matrix(stretch2, 1)))
        res = convert(doc.tobytes())
        self.assertNotIn("2024-01/[2]", res.markdown)
        self.assertIn("https://example.org/rec/2024-01/\n\n[2] Novak", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])


if __name__ == "__main__":
    unittest.main()
