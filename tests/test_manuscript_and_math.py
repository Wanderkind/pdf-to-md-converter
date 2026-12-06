# SPDX-License-Identifier: AGPL-3.0-or-later
"""Synthetic tests for manuscript and technical-paper layout edge cases."""
import unittest

import pymupdf

from pdf2md import convert
from pdf2md.converter import _vertical_rule_tables

KO_FONT = "korea"


class ManuscriptAndMathTests(unittest.TestCase):
    def test_small_font_appendix_tables_do_not_shrink_body_size(self):
        with pymupdf.open() as doc:
            # Page 1: 11.99pt heading (float rounding near 12.0) + 10pt prose + Figure caption.
            p = doc.new_page(width=595, height=842)
            p.insert_text((60, 80), "I. Overview", fontname="helv", fontsize=11.99)
            p.insert_text((60, 110), "Short introductory line without a period", fontsize=10)
            p.insert_text((60, 126), "Second prose line that completes the opening paragraph.", fontsize=10)
            p.insert_text((60, 155), "Figure 1. Summary diagram of the experimental workflow", fontsize=10)

            # Pages 2-3: large 8pt ruled tables with far more total characters than page 1.
            for pno in range(2):
                tp = doc.new_page(width=842, height=595)
                xs = [50, 180, 420, 780]
                ys = [60 + i * 24 for i in range(18)]
                for y in ys:
                    tp.draw_line((xs[0], y), (xs[-1], y), width=0.5)
                for x in xs:
                    tp.draw_line((x, ys[0]), (x, ys[-1]), width=0.5)
                for r in range(len(ys) - 1):
                    vals = (
                        ("Code", "Category", "Detailed archive record description")
                        if r == 0
                        else (f"R{pno}-{r:02d}", "Archive entry",
                              "Standardized eight-point appendix table note entry for record verification.")
                    )
                    for ci, val in enumerate(vals):
                        tp.insert_text((xs[ci] + 4, ys[r] + 15), val,
                                       fontname="hebo" if r == 0 else "helv", fontsize=8)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertIn("# I. Overview", res.markdown)
        self.assertNotIn("## Short introductory", res.markdown)
        self.assertNotIn("## Figure 1.", res.markdown)
        self.assertEqual(res.stats["tables"], 1)  # two pages merged into one table
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_nonbold_multiline_prose_block_is_not_shattered_into_headings(self):
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            p.insert_text((60, 70), "Main Section", fontname="hebo", fontsize=14)
            # Enough 10pt body prose so body_size is 10.0
            for i in range(6):
                p.insert_text((60, 100 + i * 14),
                              "Ordinary body prose sentence establishing the ten-point base size.",
                              fontsize=10)
            # Multi-line 12pt regular callout-like inset: must stay prose, not shatter into ##
            p.insert_textbox(
                pymupdf.Rect(60, 210, 420, 290),
                "This inset note uses twelve-point regular type across several lines.\n"
                "None of its lines should be promoted to headings.",
                fontsize=12,
            )
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertIn("# Main Section", res.markdown)
        self.assertNotIn("## This inset", res.markdown)
        self.assertNotIn("## None of", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_ruled_grid_stroke_overhang_and_independent_same_page_tables(self):
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            # Top table: horizontal borders overhang vertical rules by 0.25pt (half stroke width).
            xs1 = [60.0, 150.0, 320.0, 500.0]
            ys1 = [80.0, 105.0, 130.0, 155.0]
            for y in ys1:
                p.draw_line((xs1[0] - 0.25, y), (xs1[-1] + 0.25, y), width=0.5)
            for x in xs1:
                p.draw_line((x, ys1[0]), (x, ys1[-1]), width=0.5)
            rows1 = [("ID", "Title", "Status"), ("A1", "Alpha", "Open"), ("A2", "Beta", "Closed")]
            for r, vals in enumerate(rows1):
                for c, val in enumerate(vals):
                    p.insert_text((xs1[c] + 5, ys1[r] + 16), val,
                                  fontname="hebo" if r == 0 else "helv", fontsize=10)

            # Bottom open-sided table: interior column divider shifted by 2.5pt (152.5 vs 150.0).
            xs2 = [60.0, 152.5, 340.0, 500.0]
            ys2 = [240.0, 265.0, 290.0, 315.0]
            for y in ys2:
                p.draw_line((xs2[0], y), (xs2[-1], y), width=0.5)
            for x in xs2[1:-1]:
                p.draw_line((x, ys2[0]), (x, ys2[-1]), width=0.5)
            rows2 = [("Code", "Owner", "Note"), ("B1", "North", "Ready"), ("B2", "South", "Pending")]
            for r, vals in enumerate(rows2):
                for c, val in enumerate(vals):
                    p.insert_text((xs2[c] + 5, ys2[r] + 16), val,
                                  fontname="hebo" if r == 0 else "helv", fontsize=10)

            vtabs = _vertical_rule_tables(p.get_drawings(), p.get_text("words"), [])
            # Each vertical-rule table must keep its own interior column x without averaging.
            col_xs = sorted(round(c[1], 1) for _, _, c in vtabs)
            self.assertIn(150.0, col_xs)
            self.assertIn(152.5, col_xs)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertEqual(res.stats["tables"], 2)
        self.assertIn("| A1 | Alpha | Open |", res.markdown)
        self.assertIn("| B1 | North | Ready |", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_korean_wrapped_syllable_da_merges_while_real_ko_list_stays_split(self):
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            # Full-width Korean prose wrapping right before the final syllable "다."
            l1 = "오늘 회의에서 확인한 자료 가운데 중복을 제외하고 정리한 최종 서지 목록이"
            l2 = "다. 이어지는 문장에서는 각 항목의 분류 기준을 간략히 설명합니다."
            p.insert_text((60, 100), l1, fontname=KO_FONT, fontsize=10)
            p.insert_text((60, 116), l2, fontname=KO_FONT, fontsize=10)
            # Establish trailing-space convention with a word-boundary wrap on the next paragraph
            p.insert_text((60, 150), "이 문단은 단어 경계에서 줄바꿈이 일어나며 끝에 공백을 유지하여 다음 줄로 ", fontname=KO_FONT, fontsize=10)
            p.insert_text((60, 166), "자연스럽게 이어집니다.", fontname=KO_FONT, fontsize=10)
            # Real Korean alphabetical list must stay separate items
            p.insert_text((60, 210), "가. 첫 번째 기준입니다.", fontname=KO_FONT, fontsize=10)
            p.insert_text((60, 226), "나. 두 번째 기준입니다.", fontname=KO_FONT, fontsize=10)
            p.insert_text((60, 242), "다. 세 번째 기준입니다.", fontname=KO_FONT, fontsize=10)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertIn("최종 서지 목록이다. 이어지는 문장에서는", res.markdown)
        self.assertIn("\n\n가. 첫 번째 기준입니다.\n\n나. 두 번째 기준입니다.\n\n다. 세 번째 기준입니다.",
                      res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_hanging_indent_numbered_list_merges_with_wide_spacing_and_cjk_join(self):
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            # Trailing-space wrap establishes wrap_kept=True
            p.insert_text((60, 80), "아래 항목은 자료 검토 시 적용하는 공통 판정 기준을 순서대로 정리한 ", fontname=KO_FONT, fontsize=10)
            p.insert_text((60, 96), "내용입니다.", fontname=KO_FONT, fontsize=10)
            # Numbered hanging-indent item with 16pt line pitch (6pt gap = 0.6 * body_size)
            p.insert_text((60, 130), "1. 관찰 기간은 모든 일정이 종료된 이후만 포함하며 시작 전 과거력", fontname=KO_FONT, fontsize=10)
            p.insert_text((74, 146), "의 기록은 제외한다.", fontname=KO_FONT, fontsize=10)
            p.insert_text((60, 162), "2. 두 번째 기준은 별도의 항목으로 유지됩니다.", fontname=KO_FONT, fontsize=10)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertIn("1. 관찰 기간은 모든 일정이 종료된 이후만 포함하며 시작 전 과거력의 기록은 제외한다.",
                      res.markdown)
        self.assertIn("\n2. 두 번째 기준은 별도의 항목으로 유지됩니다.", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_multiline_non_cover_title_and_bold_subsections(self):
        with pymupdf.open() as doc:
            p1 = doc.new_page(width=595, height=842)
            # Centred two-line 17pt title on a dense (non-cover) page 1
            t1 = "Stability analysis of rolling elements on"
            t2 = "piecewise smooth horizontal supports"
            w1 = pymupdf.Font("helv").text_length(t1, fontsize=17)
            w2 = pymupdf.Font("helv").text_length(t2, fontsize=17)
            p1.insert_text(((595 - w1) / 2, 90), t1, fontsize=17)
            p1.insert_text(((595 - w2) / 2, 112), t2, fontsize=17)
            p1.insert_text((65, 160), "1 Introduction", fontname="hebo", fontsize=14.5)
            for i in range(12):
                p1.insert_text((65, 185 + i * 15),
                               "This paragraph fills page one so it is not classified as a sparse cover page.",
                               fontsize=11)
            p1.insert_text((65, 400), "1.1 Governing equations", fontname="hebo", fontsize=12)
            p1.insert_text((65, 422), "We formulate the contact equations in dimensionless variables.", fontsize=11)

            p2 = doc.new_page(width=595, height=842)
            p2.insert_text((65, 80), "2 Results", fontname="hebo", fontsize=14.5)
            p2.insert_text((65, 105), "2.1 Verification summary", fontname="hebo", fontsize=12)
            p2.insert_text((65, 130), "Appendix", fontname="hebo", fontsize=14.5)
            p2.insert_text((65, 155), "Appendix 1. Supplementary notes", fontname="hebo", fontsize=14.5)
            p2.insert_text((65, 185), "Additional verification details appear in this section.", fontsize=11)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertIn(f"# {t1} {t2}", res.markdown)
        self.assertIn("## 1 Introduction", res.markdown)
        self.assertIn("### 1.1 Governing equations", res.markdown)
        self.assertIn("### 2.1 Verification summary", res.markdown)
        # Distinct section headings must NOT merge into one heading
        self.assertIn("## Appendix\n\n## Appendix 1. Supplementary notes", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_display_equation_not_a_table_while_multirow_list_stays_table(self):
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            p.insert_text((65, 90), "The relation between the two quantities is written as", fontsize=11)
            # Single display equation with right-aligned equation number
            p.insert_text((240, 120), "a = b - f(b),", fontsize=11)
            p.insert_text((510, 120), "(1)", fontsize=11)
            p.insert_text((65, 150), "where f denotes the smooth response curve.", fontsize=11)
            # Multi-row two-column list (contents style) must still become a table
            for i, label in enumerate(("Overview", "Method", "Summary")):
                y = 220 + i * 16
                p.insert_text((65, y), label, fontsize=11)
                p.insert_text((480, y), str(i + 1), fontsize=11)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertIn("a = b - f(b), (1)", res.markdown)
        self.assertNotIn("| a = b - f(b), | (1) |", res.markdown)
        self.assertIn("| Overview | 1 |", res.markdown)
        self.assertIn("| Summary | 3 |", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_vector_diagram_rejected_as_table_while_shaded_table_kept(self):
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            # Vector diagram: shaded support block + circle + diagonal arrows + labels
            p.draw_rect(pymupdf.Rect(200, 160, 290, 230), color=(0, 0, 0), fill=(0.9, 0.9, 0.9))
            p.draw_line((290, 80), (290, 160), color=(0.5, 0.5, 0.5), width=0.6)
            p.draw_circle((320, 130), 42, color=(0, 0, 0), width=0.8)
            p.draw_line((290, 160), (320, 130), color=(0, 0, 0), width=0.8)
            p.draw_line((320, 130), (355, 150), color=(0, 0, 0), width=0.8)
            p.insert_text((215, 200), "support", fontsize=10)
            p.insert_text((318, 125), "C", fontsize=10)
            p.insert_text((293, 158), "O", fontsize=10)
            p.insert_text((190, 255), "Figure 1: Schematic of the rolling geometry.", fontsize=10)

            # Negative control on page 2: a real shaded 3-row table with no curves/diagonals
            p2 = doc.new_page(width=595, height=842)
            xs = [60, 220, 420]
            ys = [100, 125, 150, 175]
            p2.draw_rect(pymupdf.Rect(xs[0], ys[0], xs[-1], ys[1]), color=None, fill=(0.88, 0.88, 0.88))
            for y in ys:
                p2.draw_line((xs[0], y), (xs[-1], y), width=0.5)
            for x in xs:
                p2.draw_line((x, ys[0]), (x, ys[-1]), width=0.5)
            for r, vals in enumerate((("Metric", "Value"), ("Alpha", "1.2"), ("Beta", "3.4"))):
                for c, val in enumerate(vals):
                    p2.insert_text((xs[c] + 6, ys[r] + 16), val,
                                   fontname="hebo" if r == 0 else "helv", fontsize=10)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertEqual(res.stats["tables"], 1)
        self.assertNotIn("| support |", res.markdown)
        self.assertIn("| Alpha | 1.2 |", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_tall_inline_glyph_preserves_reading_order_and_hyphen_verify(self):
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            # Same visual baseline split across a taller inline symbol whose top sits slightly higher
            p.insert_text((80, 100), "Use scaled time t =", fontsize=11)
            p.insert_text((182, 99), "#", fontsize=15)
            p.insert_text((194, 100), "k/m and initial speed s = 1.", fontsize=11)

            # First-line indented paragraph with a typesetter's hyphen + unhyphenated occurrence
            p.insert_text((80, 160), "The local smooth continu-", fontsize=11)
            p.insert_text((65, 174), "ation remains valid everywhere.", fontsize=11)
            p.insert_text((65, 200), "This continuation establishes uniqueness.", fontsize=11)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertIn("Use scaled time t =", res.markdown)
        self.assertLess(res.markdown.index("Use scaled time"), res.markdown.index("k/m and initial speed"))
        self.assertIn("smooth continuation remains valid", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_table_cell_mixed_url_wrap_verifies_complete(self):
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            # Full-width trailing-space prose wrap establishes body_size=10 and wrap_has_spaces=True
            p.insert_text((60, 70), "다음 표는 데이터베이스별 검색 주소와 매개변수를 체계적으로 정리하여 기록한 ", fontname=KO_FONT, fontsize=10)
            p.insert_text((60, 86), "목록입니다.", fontname=KO_FONT, fontsize=10)
            url_line1 = "https://example.org/?q={검색}&pa"
            w_url = pymupdf.Font(KO_FONT).text_length(url_line1, fontsize=8)
            xs = [60, 140, round(146 + w_url + 6)]
            ys = [120, 145, 205]
            for y in ys:
                p.draw_line((xs[0], y), (xs[-1], y), width=0.5)
            for x in xs:
                p.draw_line((x, ys[0]), (x, ys[-1]), width=0.5)
            p.insert_text((66, 136), "DB", fontname="hebo", fontsize=9)
            p.insert_text((146, 136), "Query", fontname="hebo", fontsize=9)
            p.insert_text((66, 164), "Portal", fontsize=9)
            # Mixed Korean + wrapped ASCII parameter reaching the right edge of the narrow cell
            p.insert_text((146, 162), url_line1, fontname=KO_FONT, fontsize=8)
            p.insert_text((146, 174), "geSize=100&sort=asc", fontname=KO_FONT, fontsize=8)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertIn("pageSize=100", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_shaded_header_table_with_narrow_columns_not_dropped_as_cards(self):
        # Touching shaded header cells where narrow (<60pt) columns sit between wider (>=60pt)
        # columns must stay a table and must not be mistaken for separated side-by-side cards.
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            xs = [60.0, 130.0, 175.0, 325.0, 370.0, 500.0]  # widths: 70, 45, 150, 45, 130
            ys = [120.0, 144.0, 170.0, 196.0]              # header height 24 >= 20
            for c in range(len(xs) - 1):
                p.draw_rect(pymupdf.Rect(xs[c], ys[0], xs[c + 1], ys[1]),
                            color=None, fill=(0.92, 0.92, 0.92))
            for y in ys:
                p.draw_line((xs[0] - 0.25, y), (xs[-1] + 0.25, y), width=0.5)
            for x in xs:
                p.draw_line((x, ys[0]), (x, ys[-1]), width=0.5)
            rows = [
                ("Record", "Code", "Observation", "Flag", "Detail"),
                ("Entry 1", "Y", "Tracked after completion", "N", "No event"),
                ("Entry 2", "NR", "Not stated in report", "NR", "Not stated"),
            ]
            for r, vals in enumerate(rows):
                for c, val in enumerate(vals):
                    p.insert_text((xs[c] + 4, ys[r] + 15), val, fontsize=9)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertEqual(res.stats["tables"], 1, res.markdown)
        self.assertIn("| **Record** | **Code** | **Observation** | **Flag** | **Detail** |", res.markdown)
        self.assertIn("| Entry 1 | Y | Tracked after completion | N | No event |", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)


    def test_ruled_table_without_top_or_bottom_border_keeps_its_edge_rows(self):
        # Column rules run from the open top to the open bottom; horizontal rules exist only
        # between rows and overhang the side rules by 0.25pt. The first and last rows are closed
        # only by the column rules and must stay in the table.
        def page(doc, xs, h_ys, v_top, v_bot, rows):
            p = doc.new_page(width=595, height=842)
            for y in h_ys:
                p.draw_line((xs[0] - 0.25, y), (xs[-1] + 0.25, y), width=0.5)
            for x in xs:
                p.draw_line((x, v_top), (x, v_bot), width=0.5)
            for r, vals in enumerate(rows):
                for c, val in enumerate(vals):
                    p.insert_text((xs[c] + 6, v_top + 14 + r * 20), val, fontsize=10)
        with pymupdf.open() as doc:
            rows = [("41", "Lantern"), ("42", "Compass"), ("43", "Harbor"), ("44", "Meadow")]
            page(doc, (100.0, 200.0, 480.0), (120.0, 140.0, 160.0), 100.0, 180.0, rows)
            pdf = doc.tobytes()
        res = convert(pdf)
        md = res.markdown
        self.assertEqual(res.stats["tables"], 1, md)
        for a, b in rows:
            self.assertIn(f"| {a} | {b} |", md)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_column_rules_of_uneven_length_add_no_edge_row(self):
        # Only the outer rules run above the first horizontal rule: no implied top edge, so the
        # caption above the grid stays outside the table.
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            xs = (100.0, 200.0, 480.0)
            for y in (120.0, 140.0, 160.0):
                p.draw_line((xs[0], y), (xs[-1], y), width=0.5)
            for x, top in zip(xs, (100.0, 120.0, 100.0)):
                p.draw_line((x, top), (x, 160.0), width=0.5)
            p.insert_text((106, 114), "Caption line above the grid", fontsize=10)
            for r, vals in enumerate((("51", "Orchard"), ("52", "Quarry"))):
                for c, val in enumerate(vals):
                    p.insert_text((xs[c] + 6, 134 + r * 20), val, fontsize=10)
            pdf = doc.tobytes()
        md = convert(pdf).markdown
        self.assertRegex(md, r"\| \**51\** \| \**Orchard\** \|")   # first grid row (may be a header)
        self.assertIn("| 52 | Quarry |", md)
        self.assertIn("\nCaption line above the grid\n", md)      # outside the table
        self.assertNotIn("| Caption line above the grid", md)

if __name__ == "__main__":
    unittest.main()
