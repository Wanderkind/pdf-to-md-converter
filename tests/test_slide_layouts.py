# SPDX-License-Identifier: AGPL-3.0-or-later
"""Slide-style pages: words placed apart without space characters, boxes set side by side
(cards), and deliberate line breaks inside boxes.

All PDFs are synthetic with invented text.
"""
import os
import sys
import unittest

import pymupdf

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pdf2md import convert  # noqa: E402

KR = pymupdf.Font("korea")


def _pdf(draw, width=960, height=540):
    doc = pymupdf.open()
    draw(doc.new_page(width=width, height=height))
    return doc.tobytes()


def _words(page, x, y, words, size=20, gap=0.3, font=KR, leading=1.5):
    """Place each word as its own run, ``gap`` em apart, with no space characters (the way some
    presentation exports write text). ``words`` may be a list of lines (lists of words), written
    as one text block. Returns the right edge of the first line."""
    lines = words if words and isinstance(words[0], list) else [words]
    tw = pymupdf.TextWriter(page.rect)
    first_right = None
    for i, line in enumerate(lines):
        xx = x
        for w in line:
            _, last = tw.append((xx, y + i * leading * size), w, font=font, fontsize=size)
            xx = last.x + gap * size
        if first_right is None:
            first_right = xx - gap * size
    tw.write_text(page)
    return first_right


def _card(page, rect, fill=None):
    page.draw_rect(pymupdf.Rect(rect), color=(0.75, 0.78, 0.8), fill=fill, width=0.8)


class MissingWordSpaces(unittest.TestCase):
    def test_word_gaps_without_space_characters_become_spaces(self):
        def draw(p):
            _words(p, 60, 100, ["상자를", "선반", "위에", "놓는다"], size=24)
            _words(p, 60, 160, ["작은", "상자는", "위", "칸에", "둔다"], size=16)
        res = convert(_pdf(draw))
        self.assertIn("상자를 선반 위에 놓는다", res.markdown)
        self.assertIn("작은 상자는 위 칸에 둔다", res.markdown)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])

    def test_touching_or_tightly_tracked_letters_get_no_space(self):
        def draw(p):
            _words(p, 60, 100, list("상자를선반에"), size=20, gap=0.0)     # one word, glyph by glyph
            _words(p, 60, 160, list("가지런히"), size=20, gap=0.12)        # letter-spaced word
        res = convert(_pdf(draw))
        self.assertIn("상자를선반에", res.markdown)
        self.assertIn("가지런히", res.markdown)


class CardsSideBySide(unittest.TestCase):
    def _three_cards(self, p):
        heads = (["보관", "규칙"], ["운반", "순서"], ["점검", "주기"])
        bodies = ((["무거운", "상자는", "아래"], ["가벼운", "상자는", "위"]),
                  (["입구에서", "먼"], ["칸부터", "채운다"]),
                  (["매주", "월요일"], ["표를", "갱신한다"]))
        for i, (head, body) in enumerate(zip(heads, bodies)):
            x0 = 40 + i * 300
            _card(p, (x0, 120, x0 + 280, 300), fill=(0.88, 0.94, 0.93))
            _words(p, x0 + 16, 160, head, size=22)
            _words(p, x0 + 16, 210, [list(line) for line in body], size=16, leading=1.8)

    def test_cards_in_a_row_are_read_one_by_one_and_not_as_a_table(self):
        def draw(p):
            _words(p, 40, 70, ["창고", "운영", "요약"], size=30)
            self._three_cards(p)
        res = convert(_pdf(draw))
        md = res.markdown
        self.assertEqual(res.stats["tables"], 0, md)
        order = [md.index(s) for s in ("보관 규칙", "무거운 상자는 아래", "운반 순서",
                                       "입구에서 먼", "점검 주기", "표를 갱신한다")]
        self.assertEqual(order, sorted(order), md)
        self.assertTrue(res.stats["text_complete"], res.stats["missing"])

    def test_deliberate_line_breaks_inside_a_card_are_kept(self):
        def draw(p):
            self._three_cards(p)
        md = convert(_pdf(draw)).markdown
        # each card's two short lines stay apart instead of running into one sentence
        self.assertNotIn("아래 가벼운", md)
        self.assertIn("무거운 상자는 아래", md)
        self.assertIn("가벼운 상자는 위", md)

    def test_wrapped_text_that_fills_a_card_stays_one_paragraph(self):
        def draw(p):
            _card(p, (40, 100, 470, 300))
            _card(p, (490, 100, 920, 300))
            lines = [["상자는", "무게", "순서대로", "아래부터", "쌓고", "가벼운", "상자는"],
                     ["위", "칸으로", "옮긴다"]]
            right = _words(p, 56, 150, lines, size=18)
            assert 440 < right < 470, right                   # the line runs to the card edge
            _words(p, 506, 150, ["옆", "카드"], size=18)
        md = convert(_pdf(draw)).markdown
        self.assertIn("가벼운 상자는 위 칸으로 옮긴다", md)

    def test_table_with_touching_shaded_cells_stays_a_table(self):
        # Cells drawn as adjacent filled rectangles (no gaps) are a table, not cards.
        def draw(p):
            xs, ys = (40, 240, 600, 920), (120, 170, 220, 270)
            for r in range(3):
                for c in range(3):
                    fill = (0.1, 0.2, 0.3) if r == 0 else ((0.93, 0.95, 0.96) if r % 2 else (1, 1, 1))
                    p.draw_rect(pymupdf.Rect(xs[c], ys[r], xs[c + 1], ys[r + 1]), color=None, fill=fill)
            for r, row in enumerate((("Item", "Count", "Shelf"), ("Crate", "12", "North"),
                                     ("Tube", "7", "East"))):
                for c, text in enumerate(row):
                    p.insert_text((xs[c] + 12, ys[r] + 32), text, fontsize=16,
                                  color=(1, 1, 1) if r == 0 else (0, 0, 0))
        res = convert(_pdf(draw))
        self.assertEqual(res.stats["tables"], 1, res.markdown)
        self.assertIn("| Crate | 12 | North |", res.markdown)


if __name__ == "__main__":
    unittest.main()
