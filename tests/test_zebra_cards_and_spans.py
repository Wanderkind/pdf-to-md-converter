# SPDX-License-Identifier: AGPL-3.0-or-later
"""Synthetic tests for filled-hairline grids, zebra-striped tables, nested cards,
interleaved fallback-font spans, PUA bullets, wrapped URLs, and monospace code blocks."""
import unittest

import pymupdf

from pdf2md import convert
from pdf2md.converter import _reorder_interleaved_lines, map_symbol_font

KO_FONT = "korea"


def _rounded_rect(page, rect, radius=6.0, fill=None, color=None, width=0.6):
    """Draw a rounded rectangle with 4 straight sides and 4 Bezier corner arcs."""
    x0, y0, x1, y1 = rect
    r = min(radius, (x1 - x0) / 2, (y1 - y0) / 2)
    shape = page.new_shape()
    shape.draw_line((x0 + r, y0), (x1 - r, y0))
    shape.draw_bezier((x1 - r, y0), (x1, y0), (x1, y0), (x1, y0 + r))
    shape.draw_line((x1, y0 + r), (x1, y1 - r))
    shape.draw_bezier((x1, y1 - r), (x1, y1), (x1, y1), (x1 - r, y1))
    shape.draw_line((x1 - r, y1), (x0 + r, y1))
    shape.draw_bezier((x0 + r, y1), (x0, y1), (x0, y1), (x0, y1 - r))
    shape.draw_line((x0, y1 - r), (x0, y0 + r))
    shape.draw_bezier((x0, y0 + r), (x0, y0), (x0, y0), (x0 + r, y0))
    shape.finish(fill=fill, color=color, width=width, closePath=True)
    shape.commit()


class ZebraCardsAndSpansTests(unittest.TestCase):
    def test_filled_hairline_cell_grid_with_wrapped_cells_and_per_char_spaces(self):
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            p.insert_text((50, 70), "숙소 요약 예시", fontname=KO_FONT, fontsize=16)
            p.insert_text((50, 90), "아래 표는 인근 숙소별 도보 거리와 주요 특징 및 이용 안내를 한눈에 비교할 수 있게 정리한 ", fontname=KO_FONT, fontsize=10)
            p.insert_text((50, 102), "목록입니다.", fontname=KO_FONT, fontsize=10)
            f = pymupdf.Font(KO_FONT)
            line1 = "작은 항구와 소나무 숲 사이 길목에 위치하"
            line2 = "여 산책하기 좋습니다. 식당 및 "
            line3 = "편의점이 가까이 있습니다."
            xs = [50.0, 170.0, 232.0, 462.0]
            ys = [115.0, 155.0, 235.0, 295.0]
            border = (0.8, 0.84, 0.88)
            # Header fill
            for c in range(len(xs) - 1):
                p.draw_rect(pymupdf.Rect(xs[c], ys[0], xs[c + 1], ys[1]),
                            color=None, fill=(0.95, 0.96, 0.98))
            # Draw every border as per-cell filled hairline rectangles (0.8pt thick)
            for r in range(len(ys) - 1):
                for c in range(len(xs) - 1):
                    p.draw_rect(pymupdf.Rect(xs[c], ys[r], xs[c + 1], ys[r] + 0.8), color=None, fill=border)
                    p.draw_rect(pymupdf.Rect(xs[c], ys[r + 1] - 0.8, xs[c + 1], ys[r + 1]), color=None, fill=border)
                    p.draw_rect(pymupdf.Rect(xs[c], ys[r], xs[c] + 0.8, ys[r + 1]), color=None, fill=border)
                    p.draw_rect(pymupdf.Rect(xs[c + 1] - 0.8, ys[r], xs[c + 1], ys[r + 1]), color=None, fill=border)
            # Header text (wrapped across 2 lines in col 1 reaching the cell edge)
            p.insert_text((58, 133), "이름", fontname=KO_FONT, fontsize=10)
            p.insert_text((178, 133), "도보 거", fontname=KO_FONT, fontsize=10)
            p.insert_text((178, 147), "리", fontname=KO_FONT, fontsize=10)
            p.insert_text((240, 133), "설명", fontname=KO_FONT, fontsize=10)
            # Row 1: mid-word wrap + word-boundary wrap with trailing space placed char-by-char
            p.insert_text((58, 175), "남쪽 여관", fontname=KO_FONT, fontsize=10)
            p.insert_text((178, 175), "약 10분", fontname=KO_FONT, fontsize=10)
            p.insert_text((240, 175), line1, fontname=KO_FONT, fontsize=10)
            # Emit line2 character-by-character so trailing space is in its own span
            x = 240.0
            for ch in line2:
                p.insert_text((x, 191), ch, fontname=KO_FONT, fontsize=10)
                x += f.text_length(ch, fontsize=10)
            p.insert_text((240, 207), line3, fontname=KO_FONT, fontsize=10)
            # Row 2
            p.insert_text((58, 257), "동쪽 숙소", fontname=KO_FONT, fontsize=10)
            p.insert_text((178, 257), "약 15분", fontname=KO_FONT, fontsize=10)
            p.insert_text((240, 257), "역 근처라 이동이 편합니다.", fontname=KO_FONT, fontsize=10)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertEqual(res.stats["tables"], 1, res.markdown)
        self.assertIn("| **이름** | **도보 거리** | **설명** |", res.markdown)
        self.assertIn("사이 길목에 위치하여 산책하기 좋습니다. 식당 및 편의점이 가까이 있습니다.", res.markdown)
        self.assertNotIn("및편의점이", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_zebra_table_with_touching_cell_fills_and_trailing_unshaded_row(self):
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            p.insert_text((60, 70), "1. Schedule", fontname="hebo", fontsize=14)
            xs = [60.0, 160.0, 360.0, 520.0]
            row_h = 22.0
            y0 = 100.0
            rows = [
                ("Step", "Task", "Evidence"),
                ("0", "Prepare folders and logs", "Ledger ready"),
                ("1", "Verify query syntax", "Saved draft"),
                ("2", "Run archive export", "Raw files"),
                ("3", "Check duplicates across runs", "Mapping sheet"),
            ]
            for r, vals in enumerate(rows):
                ry0, ry1 = y0 + r * row_h, y0 + (r + 1) * row_h
                if r == 0:
                    for c in range(3):
                        p.draw_rect(pymupdf.Rect(xs[c], ry0, xs[c + 1], ry1),
                                    color=None, fill=(0.09, 0.23, 0.37))
                elif r % 2 == 1:
                    # Alternating shaded row (row 1, row 3); row 2 and trailing row 4 stay white
                    pass
                else:
                    for c in range(3):
                        p.draw_rect(pymupdf.Rect(xs[c], ry0, xs[c + 1], ry1),
                                    color=None, fill=(0.95, 0.96, 0.97))
                for c, val in enumerate(vals):
                    p.insert_text((xs[c] + 6, ry0 + 14), val,
                                  fontname="hebo" if r == 0 else "helv", fontsize=9,
                                  color=(1, 1, 1) if r == 0 else (0, 0, 0))
            # Trailing prose paragraph well below the final unshaded row
            p.insert_text((60, y0 + len(rows) * row_h + 26),
                          "Next step: review all exported files before screening begins.",
                          fontsize=10)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertEqual(res.stats["tables"], 1, res.markdown)
        self.assertIn("| **Step** | **Task** | **Evidence** |", res.markdown)
        self.assertIn("| 0 | Prepare folders and logs | Ledger ready |", res.markdown)
        self.assertIn("| 2 | Run archive export | Raw files |", res.markdown)
        self.assertIn("| 3 | Check duplicates across runs | Mapping sheet |", res.markdown)
        self.assertIn("Next step: review all exported files", res.markdown)
        self.assertNotIn("| Next step", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_full_width_zebra_table_stops_before_heading_and_callout(self):
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            # Full-width dark header + light/white/light rows closed by a bottom rule
            p.draw_rect(pymupdf.Rect(44, 100, 550, 126), color=None, fill=(0.08, 0.18, 0.26))
            p.draw_rect(pymupdf.Rect(44, 126, 550, 156), color=None, fill=(0.95, 0.96, 0.97))
            p.draw_line((44, 156), (550, 156), color=(0.88, 0.91, 0.92), width=0.6)
            p.draw_line((44, 186), (550, 186), color=(0.88, 0.91, 0.92), width=0.6)
            p.draw_rect(pymupdf.Rect(44, 186, 550, 216), color=None, fill=(0.95, 0.96, 0.97))
            p.draw_line((44, 216), (550, 216), color=(0.88, 0.91, 0.92), width=0.6)
            cols = (54, 170, 380)
            for r, (y, vals) in enumerate((
                (117, ("Criterion", "Observation", "Estimate")),
                (144, ("Shape", "Measured profile notes", "Group A")),
                (174, ("Behavior", "Daily routine notes", "Group B")),
                (204, ("Baseline", "Sleep and appetite notes", "Group A")),
            )):
                for x, val in zip(cols, vals):
                    p.insert_text((x, y), val, fontname="hebo" if r == 0 else "helv",
                                  fontsize=9, color=(1, 1, 1) if r == 0 else (0, 0, 0))
            # Badge + heading directly below the closed table bottom border
            _rounded_rect(p, (44, 218, 63, 237), radius=4, fill=(0.11, 0.4, 0.49))
            p.insert_text((50, 231), "3", fontname="hebo", fontsize=9, color=(1, 1, 1))
            p.insert_text((72, 232), "Review guidelines for final summary", fontname="hebo", fontsize=12)
            # Shaded callout box below the heading on the exact same left/right margins
            _rounded_rect(p, (44, 248, 550, 310), radius=6, fill=(0.95, 0.96, 0.97))
            p.insert_text((56, 272), "Compare all three criteria before writing the provisional summary.", fontsize=9)
            p.insert_text((56, 292), "Distinguish provisional estimates from formal conclusions.", fontsize=9)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertEqual(res.stats["tables"], 1, res.markdown)
        self.assertIn("| **Criterion** | **Observation** | **Estimate** |", res.markdown)
        self.assertIn("| Behavior | Daily routine notes | Group B |", res.markdown)
        self.assertIn("# 3 Review guidelines for final summary", res.markdown)
        self.assertNotIn("| **Review", res.markdown)
        self.assertIn("> Compare all three criteria", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_stacked_rounded_cards_stay_non_table_and_nested_side_by_side_cards_keep_order(self):
        with pymupdf.open() as doc:
            # Page 1: stacked white rounded cards with number badges must NOT become a table
            p1 = doc.new_page(width=595, height=842)
            p1.insert_text((50, 60), "Guide Overview", fontname="hebo", fontsize=16)
            for i, (num, title, body) in enumerate((
                ("01", "First Step", "Record measurements and sketch an outline diagram."),
                ("02", "Second Step", "Compare your notes with one independent reviewer."),
                ("03", "Third Step", "Track recurring patterns rather than single events."),
            )):
                y = 100 + i * 68
                _rounded_rect(p1, (44, y, 550, y + 56), radius=6, fill=(1, 1, 1), color=(0.88, 0.92, 0.93))
                _rounded_rect(p1, (55, y + 10, 82, y + 36), radius=4, fill=(0.87, 0.94, 0.94))
                p1.insert_text((62, y + 27), num, fontname="hebo", fontsize=9)
                p1.insert_text((94, y + 22), title, fontname="hebo", fontsize=10)
                p1.insert_text((94, y + 40), body, fontsize=9)

            # Page 2: two side-by-side outer cards containing nested sub-cards
            p2 = doc.new_page(width=595, height=842)
            p2.insert_text((50, 60), "Two-Page Layout", fontname="hebo", fontsize=14)
            cards = (
                (44, 290, "Left Card", ("L-Item 1", "Left first detail"), ("L-Item 2", "Left second detail")),
                (304, 550, "Right Card", ("R-Item 1", "Right first detail"), ("R-Item 2", "Right second detail")),
            )
            for x0, x1, head, sub1, sub2 in cards:
                _rounded_rect(p2, (x0, 100, x1, 250), radius=6, fill=(1, 1, 1), color=(0.88, 0.92, 0.93))
                _rounded_rect(p2, (x0, 100, x1, 134), radius=6, fill=(0.08, 0.18, 0.26))
                p2.insert_text((x0 + 12, 122), head, fontname="hebo", fontsize=11, color=(1, 1, 1))
                for si, (st, sb) in enumerate((sub1, sub2)):
                    sy = 146 + si * 48
                    _rounded_rect(p2, (x0 + 10, sy, x1 - 10, sy + 38), radius=4, fill=(0.95, 0.96, 0.97))
                    p2.insert_text((x0 + 18, sy + 15), st, fontname="hebo", fontsize=9)
                    p2.insert_text((x0 + 18, sy + 30), sb, fontsize=8.5)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertEqual(res.stats["tables"], 0, res.markdown)
        order = [res.markdown.index(s) for s in (
            "Left Card", "L-Item 1", "L-Item 2", "Right Card", "R-Item 1", "R-Item 2"
        )]
        self.assertEqual(order, sorted(order), res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_interleaved_fallback_punctuation_reorders_while_keeping_drop_shadow_separate(self):
        # Simulate LibreOffice/Word fallback punctuation sitting slightly above the baseline
        # inside the x-span of the main text line.
        def mk_chars(text, x0, y0, y1, step=10.0):
            return [{"c": ch, "origin": (x0 + i * step, y1 - 2),
                     "bbox": (x0 + i * step, y0, x0 + (i + 1) * step, y1)}
                    for i, ch in enumerate(text)]

        raw = {
            "blocks": [{
                "type": 0,
                "bbox": (60.0, 100.0, 260.0, 120.0),
                "lines": [
                    {
                        "dir": (1.0, 0.0),
                        "bbox": (130.0, 100.0, 150.0, 120.0),
                        "spans": [{"font": "Fallback", "size": 15.0, "flags": 16, "color": 0,
                                   "chars": mk_chars("—", 135.0, 100.0, 120.0, 12.0)}],
                    },
                    {
                        "dir": (1.0, 0.0),
                        "bbox": (60.0, 102.0, 260.0, 119.0),
                        "spans": [{"font": "MainBold", "size": 15.0, "flags": 16, "color": 0,
                                   "chars": mk_chars("0. Map ", 60.0, 102.0, 119.0, 10.0)
                                   + mk_chars(" ", 135.0, 102.0, 119.0, 12.0)
                                   + mk_chars(" First", 150.0, 102.0, 119.0, 10.0)}],
                    },
                ],
            }]
        }
        changed = _reorder_interleaved_lines(raw)
        self.assertTrue(changed)
        self.assertEqual(len(raw["blocks"][0]["lines"]), 1)
        joined = "".join(c["c"] for sp in raw["blocks"][0]["lines"][0]["spans"] for c in sp["chars"])
        self.assertEqual(joined, "0. Map — First")

        # Negative test: drop-shadow duplicate lines must NOT be merged together
        shadow_raw = {
            "blocks": [{
                "type": 0,
                "bbox": (100.0, 60.0, 200.0, 80.0),
                "lines": [
                    {"dir": (1.0, 0.0), "bbox": (101.0, 61.0, 161.0, 77.0),
                     "spans": [{"font": "Main", "size": 16.0, "flags": 0, "color": 0xAAAAAA,
                                "chars": mk_chars("Title", 101.0, 61.0, 77.0, 12.0)}]},
                    {"dir": (1.0, 0.0), "bbox": (100.0, 60.0, 160.0, 76.0),
                     "spans": [{"font": "Main", "size": 16.0, "flags": 0, "color": 0,
                                "chars": mk_chars("Title", 100.0, 60.0, 76.0, 12.0)}]},
                ],
            }]
        }
        self.assertFalse(_reorder_interleaved_lines(shadow_raw))
        self.assertEqual(len(shadow_raw["blocks"][0]["lines"]), 2)

    def test_opensymbol_pua_bullet_hanging_indent_and_wrapped_url(self):
        self.assertEqual(map_symbol_font("OpenSymbol", "\uf0b7"), "•")
        self.assertEqual(map_symbol_font("ABCDEE+Symbol", "\uf0b7"), "•")
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            # Full-width Korean prose wrap with trailing space to establish wrap_kept=True
            p.insert_text((60, 70), "이 문서는 문헌 검색 절차와 온라인 참고 자료 목록을 순서대로 정리한 ",
                          fontname=KO_FONT, fontsize=10)
            p.insert_text((60, 86), "안내서입니다.", fontname=KO_FONT, fontsize=10)
            # Bullet with hanging indent breaking a Korean word mid-word at full width
            p.insert_text((60, 120), "• 검색 단계에서는 포괄적인 용어를 허용하여 매우 높은 재현성을 확보하",
                          fontname=KO_FONT, fontsize=10)
            p.insert_text((74, 136), "되, 최종 포함 여부는 선별 단계에서 판단한다.",
                          fontname=KO_FONT, fontsize=10)
            # Bullet with wrapped URL (bullet in KO_FONT + URL in proportional helv) followed by
            # another bullet that must stay separate
            p.insert_text((60, 162), "•", fontname=KO_FONT, fontsize=10)
            p.insert_text((72, 162), "Online manual: https://example.org/docs/guide/2.4.2-search-selecti",
                          fontname="helv", fontsize=10)
            p.insert_text((74, 178), "on", fontname="helv", fontsize=10)
            p.insert_text((60, 194), "•", fontname=KO_FONT, fontsize=10)
            p.insert_text((72, 194), "Second link: https://example.org/help/",
                          fontname="helv", fontsize=10)
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertIn("- 검색 단계에서는 포괄적인 용어를 허용하여 매우 높은 재현성을 확보하되, 최종 포함 여부는 선별 단계에서 판단한다.",
                      res.markdown)
        self.assertIn("- Online manual: https://example.org/docs/guide/2.4.2-search-selection",
                      res.markdown)
        self.assertIn("\n\n- Second link: https://example.org/help/", res.markdown)
        self.assertNotIn("selection- Second", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)

    def test_monospace_code_blocks_with_cjk_and_long_lines_are_fenced(self):
        with pymupdf.open() as doc:
            p = doc.new_page(width=595, height=842)
            for i in range(4):
                p.insert_text((60, 70 + i * 15),
                              "This guide explains the directory layout and query syntax used in the workflow.",
                              fontsize=10)
            # Shaded monospace query/tree block emitted line-by-line
            code_lines = [
                (70, "00_ARCHIVE/"),
                (78, "plan_v1.md"),
                (78, "..."),
                (70, 'query = ("pattern analysis" OR "syndrome review") AND (marker OR hormone)'),
            ]
            y = 155.0
            for x, text in code_lines:
                p.draw_rect(pymupdf.Rect(64, y - 9, 530, y + 3), color=None, fill=(0.95, 0.96, 0.98))
                p.insert_text((x, y), text, fontname="cour", fontsize=8)
                y += 12.0
            pdf = doc.tobytes()

        res = convert(pdf)
        self.assertIn("```\n00_ARCHIVE/\n", res.markdown)
        self.assertIn("  plan_v1.md\n  ...\n", res.markdown)
        self.assertIn('query = ("pattern analysis" OR "syndrome review") AND (marker OR hormone)\n```',
                      res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats)


if __name__ == "__main__":
    unittest.main()
