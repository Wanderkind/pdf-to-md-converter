# SPDX-License-Identifier: AGPL-3.0-or-later
"""Line breaks the layout cannot decide, decided from the document's own vocabulary.

Each rule has a positive case (evidence elsewhere in the PDF decides), a negative case
(evidence points the other way, or the rule must not apply) and a fallback case (no
evidence: conservative output plus a warning naming the page and the break). All text is
invented for these tests.
"""
import os
import sys
import unittest

import pymupdf

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pdf2md import convert  # noqa: E402
from pdf2md.converter import spans_to_md  # noqa: E402

LEFT, EDGE = 54, 500


def _drawn_width(text, font, size):
    """Width of the text as actually drawn (font metrics of built-in CJK fonts can differ)."""
    doc = pymupdf.open()
    page = doc.new_page(width=2000, height=200)
    page.insert_text((10, 100), text, fontname=font, fontsize=size)
    words = page.get_text("words")
    return max(w[2] for w in words) - 10


def _line(page, y, text, font="helv", size=11, end=None, x=LEFT):
    """Draw one line; with ``end`` the line is stretched to end exactly there (full width)."""
    morph = None
    if end is not None:
        morph = (pymupdf.Point(x, y), pymupdf.Matrix((end - x) / _drawn_width(text, font, size), 1))
    page.insert_text((x, y), text, fontname=font, fontsize=size, morph=morph)


def _pdf(draw, pages=1, height=842):
    doc = pymupdf.open()
    for n in range(pages):
        draw(doc.new_page(width=595, height=height), n)
    return doc.tobytes()


def _korean_wrap(control=None):
    """A Korean paragraph broken inside 재정렬했습니다 by a full-width line without any
    trailing-space evidence, plus another one broken between the words 자료 and 목록을."""
    def draw(page, _):
        _line(page, 100, "보관 담당자는 오래된 상자를 열어 모든 문서를 한곳에 모아 재정", "korea", end=EDGE)
        _line(page, 117, "렬했습니다. 나머지는 창고에 두었습니다.", "korea")
        _line(page, 160, "다음 달에는 새로 온 직원이 모든 상자를 살펴보고 회의 전에 자료", "korea", end=EDGE)
        _line(page, 177, "목록을 만들었습니다. 사본은 따로 두었습니다.", "korea")
        if control:
            _line(page, 240, control, "korea")
    return _pdf(draw)


class KoreanBreaksWithoutSpaceEvidence(unittest.TestCase):
    def test_document_vocabulary_decides_both_breaks(self):
        res = convert(_korean_wrap("재정렬했습니다 / 자료 목록을"))
        self.assertIn("한곳에 모아 재정렬했습니다.", res.markdown)
        self.assertIn("회의 전에 자료 목록을 만들었습니다.", res.markdown)
        self.assertEqual(res.warnings, [])
        self.assertEqual(res.stats["line_breaks"], {"joined_by_document_vocabulary": 1,
                                                    "space_kept_by_document_vocabulary": 1})
        self.assertTrue(res.stats["text_complete"])

    def test_without_evidence_keeps_space_and_warns(self):
        res = convert(_korean_wrap())
        self.assertIn("모아 재정 렬했습니다.", res.markdown)
        self.assertIn("전에 자료 목록을", res.markdown)
        self.assertEqual(res.stats["line_breaks"], {"ambiguous_cjk_break_space_kept": 2})
        self.assertEqual(len(res.warnings), 2)
        self.assertTrue(all(w.startswith("page 1: ambiguous line break") for w in res.warnings))
        self.assertIn("재정|렬했습니다", res.warnings[0])
        self.assertTrue(res.stats["text_complete"])

    def test_conflicting_evidence_is_a_fallback(self):
        res = convert(_korean_wrap("재정렬했습니다 / 재정 렬했습니다"))
        self.assertIn("모아 재정 렬했습니다.", res.markdown)
        self.assertTrue(any("both joined and separated" in w for w in res.warnings))

    def test_trailing_space_evidence_takes_precedence(self):
        # Word-boundary wraps keep their trailing space, so a missing space means a split word,
        # whatever other occurrences elsewhere suggest.
        def draw(page, _):
            _line(page, 100, "보관 담당자는 오래된 상자를 열어 모든 문서를 한곳에 모아 두고 ", "korea", end=EDGE)
            _line(page, 117, "확인했습니다.", "korea")
            _line(page, 160, "다음 달에는 새로 온 직원이 모든 상자를 살펴보고 회의 전에 재정", "korea", end=EDGE)
            _line(page, 177, "렬했습니다.", "korea")
            _line(page, 240, "재정 렬했습니다", "korea")
        res = convert(_pdf(draw))
        self.assertIn("회의 전에 재정렬했습니다.", res.markdown)
        self.assertEqual(res.warnings, [])
        self.assertEqual(res.stats["line_breaks"], {})


def _ruled_cell_table(control=None):
    """A ruled grid whose middle cell holds 점검완료표를 제출함, broken after 점검완료."""
    def draw(page, _):
        x, y, widths, heights = LEFT, 100, (90, 160, 100), (26, 46)
        right = x + sum(widths)
        xx = x
        for w in [*widths, 0]:
            page.draw_line((xx, y), (xx, y + sum(heights)), width=0.6)
            xx += w
        for yy in (y, y + heights[0], y + sum(heights)):
            page.draw_line((x, yy), (right, yy), width=0.6)
        for i, text in enumerate(("Item", "Note", "State")):
            _line(page, y + 17, text, "hebo", 10, x=x + 8 + sum(widths[:i]))
        _line(page, y + 44, "ROW-1", size=10, x=x + 8)
        _line(page, y + 38, "점검완료", "korea", 10, x=x + 98)
        _line(page, y + 54, "표를 제출함", "korea", 10, x=x + 98)
        _line(page, y + 44, "DONE", size=10, x=x + 258)
        if control:
            _line(page, 260, control, "korea", 10)
    return _pdf(draw)


class TableCellBreaks(unittest.TestCase):
    def test_vocabulary_rejoins_word_inside_its_cell(self):
        res = convert(_ruled_cell_table("제출된 점검완료표를 보관함"))
        self.assertIn("| ROW-1 | 점검완료표를 제출함 | DONE |", res.markdown)
        self.assertEqual(res.stats["line_breaks"], {"joined_by_document_vocabulary": 1})
        self.assertEqual(res.warnings, [])
        self.assertTrue(res.stats["text_complete"])

    def test_cell_without_evidence_keeps_space_and_warns(self):
        res = convert(_ruled_cell_table())
        self.assertIn("| ROW-1 | 점검완료 표를 제출함 | DONE |", res.markdown)
        self.assertEqual(len(res.warnings), 1)
        self.assertIn("page 1: ambiguous table-cell line break", res.warnings[0])
        self.assertIn("점검완료|표를", res.warnings[0])


def _hyphen_doc(control=None, start="flow"):
    def draw(page, _):
        _line(page, 100, "Every crate in the eastern hall was opened, counted and marked as well-", end=EDGE)
        _line(page, 117, "kept before the inspectors began the final recon-", end=None)
        _line(page, 160, "The inspectors then wrote a short note on the shelving plan for the recon-", end=EDGE)
        _line(page, 177, f"struction work and the {start} of goods.")
        if control:
            _line(page, 240, control)
    return _pdf(draw)


class HyphenBreaks(unittest.TestCase):
    def test_vocabulary_removes_or_keeps_the_hyphen(self):
        res = convert(_hyphen_doc("Notes: reconstruction plan; well-kept crates."))
        self.assertIn("marked as well-kept before", res.markdown)
        self.assertIn("for the reconstruction work", res.markdown)
        self.assertEqual(res.stats["line_breaks"], {"hyphen_kept_by_document_vocabulary": 1,
                                                    "hyphen_removed_by_document_vocabulary": 1})
        self.assertEqual(res.warnings, [])
        self.assertTrue(res.stats["text_complete"])

    def test_without_evidence_keeps_printed_hyphen_and_warns(self):
        res = convert(_hyphen_doc())
        self.assertIn("for the recon-struction work", res.markdown)
        self.assertIn("as well-kept", res.markdown)
        self.assertEqual(res.stats["line_breaks"], {"ambiguous_hyphen_kept": 2})
        self.assertTrue(all("ambiguous hyphen" in w and w.startswith("page 1") for w in res.warnings))
        self.assertTrue(any("recon-|struction" in w for w in res.warnings))

    def test_uppercase_or_digit_continuation_is_not_a_candidate(self):
        def draw(page, _):
            _line(page, 100, "The visiting team compared the archive records from the Smith-", end=EDGE)
            _line(page, 117, "Jones collection with the 2019 list.")
            _line(page, 160, "Shelf labels were reprinted for the boxes counted during the COVID-", end=EDGE)
            _line(page, 177, "19 closure period.")
        res = convert(_pdf(draw))
        self.assertIn("Smith-Jones collection", res.markdown)
        self.assertIn("COVID-19 closure", res.markdown)
        self.assertEqual(res.warnings, [])
        self.assertEqual(res.stats["line_breaks"], {})

    def test_explicit_soft_hyphen_is_removed_without_evidence(self):
        span = lambda t: {"text": t, "font": "Helvetica", "flags": 0, "size": 11, "bbox": (0, 0, 1, 1)}
        lines = [{"spans": [span("the recon­")], "bbox": (0, 0, 1, 1)},
                 {"spans": [span("struction work")], "bbox": (0, 0, 1, 1)}]
        self.assertEqual(spans_to_md(lines, markup=False), "the reconstruction work")


class BranchRegressions(unittest.TestCase):
    """Real report layouts that the explicit-grid table builder and running-text rules missed."""

    def _shaded_table(self, page, y):
        """A table drawn the way office suites export it: shaded bands, no vertical rules."""
        rows = [("Field", "Meaning", "Use"),
                ("Typed object", "Item, place, record, ", "Prevents mixed"),
                ("", "holder or count", "categories"),
                ("Constraint", "Rule, order, date or ", "Machine checks"),
                ("", "inclusion limit", "")]
        tops = [y, y + 26, y + 26, y + 70, y + 70]
        for i, (top, h) in enumerate(((y, 26), (y + 26, 44), (y + 70, 44))):
            page.draw_rect(pymupdf.Rect(LEFT, top, 520, top + h), color=None,
                           fill=(0.15, 0.3, 0.4) if i == 0 else ((0.95, 0.96, 0.98) if i % 2 else (1, 1, 1)))
            page.draw_line((LEFT, top + h), (520, top + h), width=0.4, color=(0.7, 0.7, 0.7))
        for r, (row, top) in enumerate(zip(rows, tops)):
            dy = 17 if r == 0 else (17 if r in (1, 3) else 31)
            for c, text in enumerate(row):
                if text:
                    kw = dict(font="hebo", size=9) if r == 0 else dict(size=9)
                    _line(page, top + dy, text, x=(62, 190, 370)[c], **kw)
                    if r == 0:
                        pass
        page.draw_line((LEFT, y), (520, y), width=0.4, color=(0.7, 0.7, 0.7))

    def test_shaded_table_has_no_phantom_cells_and_keeps_wrap_spaces(self):
        res = convert(_pdf(lambda page, _: self._shaded_table(page, 120)))
        table = [l for l in res.markdown.splitlines() if l.startswith("|")]
        self.assertTrue(table, res.markdown)
        self.assertTrue(all(l.count("|") == 4 for l in table), table)       # three columns only
        self.assertFalse(any(l.replace("|", "").strip() == "" for l in table[2:]), table)
        self.assertIn("Item, place, record, holder or count", res.markdown)
        self.assertIn("Rule, order, date or inclusion limit", res.markdown)
        self.assertTrue(res.stats["text_complete"])

    def test_numbered_footer_on_every_page_is_running_text(self):
        def draw(page, n):
            _line(page, 100, f"Body text of section {n + 1} describes the storage plan.")
            _line(page, 810, f"Storage handbook | Draft {n + 1}", size=8)
        res = convert(_pdf(draw, pages=4))
        self.assertNotIn("Storage handbook", res.markdown)
        self.assertIn("section 4 describes", res.markdown)

    def test_numbered_label_on_two_pages_is_kept(self):
        def draw(page, n):
            _line(page, 100, "Each sheet carries its own sample label at the bottom.")
            _line(page, 810, f"Sample {31 + n}", size=10)
        res = convert(_pdf(draw, pages=2))
        self.assertIn("Sample 31", res.markdown)
        self.assertIn("Sample 32", res.markdown)

    def test_text_check_follows_body_into_bottom_zone_and_respects_page_breaks(self):
        def draw(page, n):
            if n == 0:
                # a word-boundary wrap that keeps its trailing space: this PDF keeps spaces
                _line(page, 60, "보관 담당자는 오래된 상자를 열어 모든 문서를 한곳에 모아 두었으며 ", "korea", end=EDGE)
                _line(page, 77, "남은 상자는 따로 두었습니다.", "korea")
                for i in range(44):
                    _line(page, 110 + i * 15, "Filler line describing shelf contents in some detail.")
                # the last body line runs into the bottom margin zone, wrapped inside a word
                _line(page, 790, "점검을 마친 뒤 담당자는 오래된 상자를 모두 정리하여 창고로 옮", "korea", end=EDGE)
                _line(page, 806, "겼습니다", "korea")
            else:
                _line(page, 60, "Answer: the second option.")
        res = convert(_pdf(draw, pages=2))
        self.assertIn("창고로 옮겼습니다", res.markdown)
        self.assertTrue(res.stats["text_complete"], (res.stats["missing"], res.stats["extra"]))


if __name__ == "__main__":
    unittest.main()
