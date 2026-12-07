# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the web app's sample PDF: one document that exercises every layout the converter handles.

    python tests/showcase_pdf.py        # writes web/sample.pdf

All text is invented. Latin text uses the fonts built into PyMuPDF. Korean text embeds a subset
of Noto Sans KR (SIL Open Font License) when that font is installed, and otherwise falls back to
PyMuPDF's built-in Korean font, which extracts to the same text. tests/test_showcase.py checks
that every feature converts as described.
"""
import os

import pymupdf

W, H = 595, 842
LEFT, RIGHT = 60, 535
GUTTER = 312                         # left edge of the right-hand column on the columns page
INK = (0.12, 0.16, 0.22)
ACCENT = (0.10, 0.30, 0.45)
CODE = (0.20, 0.25, 0.45)
SHADE = (0.93, 0.95, 0.97)
CALLOUT = (0.96, 0.94, 0.88)
RULE = (0.55, 0.60, 0.66)
BODY = 10

# Korean font: Noto Sans KR if available (set PDF2MD_KR_FONT to point at it), else built-in.
_KR_CANDIDATES = [os.environ.get("PDF2MD_KR_FONT", ""), "C:/Windows/Fonts/NotoSansKR-Regular.ttf",
                  "/usr/share/fonts/truetype/noto/NotoSansKR-Regular.ttf",
                  os.path.expanduser("~/Library/Fonts/NotoSansKR-Regular.ttf")]
KR_FILE = next((f for f in _KR_CANDIDATES if f and os.path.isfile(f)), None)
KR = "kr" if KR_FILE else "korea"


def _font(page, font):
    if font == "kr":
        page.insert_font(fontname="kr", fontfile=KR_FILE)
    return font


def drawn_width(text, font, size):
    """Width of text as drawn (built-in CJK font metrics differ from Font.text_length)."""
    doc = pymupdf.open()
    page = doc.new_page(width=3000, height=200)
    page.insert_text((10, 100), text, fontname=_font(page, font), fontsize=size)
    return max(w[2] for w in page.get_text("words")) - 10


def text(page, x, y, s, font="helv", size=BODY, color=INK, end=None):
    """One line of text; with ``end`` it is stretched to end exactly there (a full-width line)."""
    morph = None
    if end is not None:
        stretch = (end - x) / drawn_width(s, font, size)
        assert 0.8 <= stretch <= 1.35, (stretch, s)
        morph = (pymupdf.Point(x, y), pymupdf.Matrix(stretch, 1))
    page.insert_text((x, y), s, fontname=_font(page, font), fontsize=size, color=color, morph=morph)


def runs(page, x, y, parts, size=BODY):
    """A line made of differently styled fragments: [(text, font), ...]."""
    for s, font in parts:
        page.insert_text((x, y), s, fontname=font, fontsize=size, color=INK)
        x += pymupdf.get_text_length(s, fontname=font, fontsize=size)


def para(page, y, s, x=LEFT, right=RIGHT, font="helv", size=BODY, leading=15):
    """A ragged-right paragraph. Like many word processors, wrapped lines keep their trailing
    space at the word boundary. Returns the y of the next line."""
    words, line = s.split(), ""
    for word in words:
        trial = f"{line} {word}".strip()
        if line and pymupdf.get_text_length(trial, fontname=font, fontsize=size) > right - x:
            text(page, x, y, line + " ", font, size)
            y += leading
            line = word
        else:
            line = trial
    text(page, x, y, line, font, size)
    return y + leading


def h2(page, y, s, font="hebo"):
    text(page, LEFT, y, s, font, 17.5, ACCENT)


def h3(page, y, s, font="hebo"):
    text(page, LEFT, y, s, font, 12.5, ACCENT)


def chrome(page, n):
    """Running header and page number: removed from the Markdown."""
    text(page, 360, 32, "PDF TO MARKDOWN | LAYOUT SHOWCASE", "hebo", 7.5, RULE)
    text(page, RIGHT - 30, 815, f"Page {n}", size=8, color=RULE)


def ruled_table(page, x, y, widths, rows, height=24, stripes=False):
    """Ruled grid with a shaded header and, optionally, shaded alternate rows. A cell may hold
    several lines: a list of strings."""
    right = x + sum(widths)
    heights = [height if all(isinstance(c, str) for c in row) else height + 13 for row in rows]
    page.draw_rect(pymupdf.Rect(x, y, right, y + heights[0]), color=None, fill=ACCENT)
    if stripes:
        top = y
        for r, h in enumerate(heights):
            if r and r % 2 == 0:
                page.draw_rect(pymupdf.Rect(x, top, right, top + h), color=None, fill=SHADE)
            top += h
    xx = x
    for w in [*widths, 0]:
        page.draw_line((xx, y), (xx, y + sum(heights)), color=RULE, width=0.6)
        xx += w
    yy = y
    for r, (h, row) in enumerate(zip(heights, rows)):
        page.draw_line((x, yy), (right, yy), color=RULE, width=0.6)
        xx = x
        for w, cell in zip(widths, row):
            lines = [cell] if isinstance(cell, str) else cell
            for i, s in enumerate(lines):
                text(page, xx + 7, yy + 16 + i * 13, s, "hebo" if r == 0 else "helv", 9,
                     (1, 1, 1) if r == 0 else INK)
            xx += w
        yy += h
    page.draw_line((x, yy), (right, yy), color=RULE, width=0.6)
    return yy


def chart_png():
    """A small bar chart rendered to PNG with PyMuPDF itself (no image library needed)."""
    doc = pymupdf.open()
    p = doc.new_page(width=300, height=150)
    p.draw_rect(p.rect, color=None, fill=(0.97, 0.98, 0.99))
    p.draw_line((30, 125), (285, 125), color=RULE, width=1.2)
    for i, v in enumerate((60, 95, 75, 110, 88)):
        p.draw_rect(pymupdf.Rect(45 + i * 48, 125 - v, 75 + i * 48, 125), color=None, fill=ACCENT)
    return p.get_pixmap(dpi=144).tobytes("png")


TASKS = ["Boxes moved to the east wing", "Fragile items wrapped", "Maps scanned and filed",
         "Duplicates marked", "Ledgers counted", "Photographs sleeved", "Damaged spines noted",
         "Index cards sorted", "Shelf labels reprinted", "Loose pages boxed", "Catalogue updated",
         "Folders relabelled", "Dust covers replaced", "Oversize items flagged", "Copies compared",
         "Inventory signed off", "Missing items listed", "Return slips filed", "Keys handed over",
         "Final check done", "Room locked"]
STATES = ["Done", "In progress", "Waiting"]
SHELVES = [("Shelf A", ["Labels checked against the ", "inventory register"], "Done")] + [
    (f"Shelf {chr(66 + i)}", task, STATES[i % 3]) for i, task in enumerate(TASKS)]


def build() -> bytes:
    doc = pymupdf.open()

    # ---- page 1: cover (centred block, one title, drop shadow) -----------------------
    p = doc.new_page(width=W, height=H)
    text(p, LEFT, 250, "SAMPLE DOCUMENT", "hebo", 12, ACCENT)
    for dy, color in ((1.2, (0.78, 0.80, 0.84)), (0, INK)):      # grey shadow, then the title
        text(p, LEFT + dy, 290 + dy, "PDF to Markdown", "hebo", 30, color)
        text(p, LEFT + dy, 328 + dy, "Layout Showcase", "hebo", 30, color)
    text(p, LEFT, 362, "One document with every layout the converter rebuilds", "heit", 13, INK)
    text(p, LEFT, 392, "Edition 2  -  December 2026", size=BODY, color=RULE)

    # ---- page 2: text ------------------------------------------------------------------
    p = doc.new_page(width=W, height=H)
    chrome(p, 2)
    h2(p, 80, "1. Text")
    h3(p, 110, "1.1 Paragraphs and emphasis")
    y = para(p, 132, "Every word of the body text is kept. Font sizes become heading levels, the "
                     "running header and the page numbers are removed, and a paragraph is joined "
                     "back together when a page break or a column interrupts it.")
    runs(p, LEFT, y, [("Inline styles survive: ", "helv"), ("bold", "hebo"), (", ", "helv"),
                      ("italic", "heit"), (" and ", "helv"), ("both together", "hebi"), (".", "helv")])
    y = para(p, y + 15, "Printed Markdown characters stay literal: *stars*, [brackets](parentheses), "
                        "<angle tags> and a `backtick` are escaped.")
    h3(p, y + 14, "1.2 Lists")
    p.insert_htmlbox(pymupdf.Rect(LEFT, y + 22, RIGHT, y + 80),
                     "<ul style='font-family:sans-serif;font-size:10px'>"
                     "<li>Bullets become a Markdown list.</li>"
                     "<li>Each item stays on its own line.</li>"
                     "<li>Wrapped items are joined back together.</li></ul>")
    y += 92
    for i, s in enumerate(("1. Numbered steps keep their numbers.", "2. Short lines stay separate.",
                           "3. The list ends where the next paragraph starts.")):
        text(p, LEFT, y + i * 15, s)
    h3(p, y + 62, "1.3 Call-out box")
    box = pymupdf.Rect(LEFT, y + 74, RIGHT, y + 128)
    p.draw_rect(box, color=None, fill=CALLOUT)
    text(p, LEFT + 10, y + 92, "Key point", "hebo", 10.5)
    text(p, LEFT + 10, y + 110, "A shaded box becomes a block quote with its title on the first line.")
    y += 160
    h3(p, y, "1.4 Hyphens at line ends")
    text(p, LEFT, y + 22, "The storage plan for the old building was revised twice before the committee finally approved the recon-",
         end=RIGHT)
    text(p, LEFT, y + 37, "struction of the east wing.")
    text(p, LEFT, y + 60, "The archive keeps all of its shelf labels in a single, well-known format so that each well-",
         end=RIGHT)
    text(p, LEFT, y + 75, "known label can always be found again.")
    y = para(p, y + 98, "Whether such a hyphen belongs to the word is decided from the document "
                        "itself: the reconstruction plan is printed whole on this page, and well-known "
                        "with its hyphen. A soft hyphen in the text layer is always removed.")
    h3(p, y + 14, "1.5 Paragraphs across pages")
    text(p, LEFT, y + 36, "This paragraph runs past the bottom of the page, and the converter then quietly joins the",
         end=RIGHT)

    # ---- page 3: continuation, ruled table starting --------------------------------------
    p = doc.new_page(width=W, height=H)
    chrome(p, 3)
    text(p, LEFT, 70, "two halves back into one paragraph.")
    h2(p, 112, "2. Tables")
    h3(p, 140, "2.1 Ruled table continued on the next page")
    y = para(p, 162, "Cells are rebuilt one by one. A wrapped cell keeps its words, and a table "
                     "that continues on the next page becomes one table with one header row.")
    header = ("Item", "Description", "Status")
    ruled_table(p, LEFT, y + 8, (90, 250, 135), [header] + SHELVES[:21])

    # ---- page 4: continued table, shaded table, two-column list, code ------------------
    p = doc.new_page(width=W, height=H)
    chrome(p, 4)
    yy = ruled_table(p, LEFT, 60, (90, 250, 135), [header] + SHELVES[21:])
    h3(p, yy + 40, "2.2 Striped rows and wrapped cells")
    y = ruled_table(p, LEFT, yy + 56, (90, 250, 135), [
        ("Field", "Meaning", "Example"),
        ("Code", "Short identifier of a box", "BX-104"),
        ("Place", ["Room and shelf, ", "written as one string"], ["East wing, ", "shelf 3"]),
        ("Weight", "Kilograms, rounded to one decimal", "12.5"),
    ], stripes=True)
    h3(p, y + 34, "2.3 Three-line table")
    y += 50
    for ry, w in ((y, 1.0), (y + 20, 0.5)):
        p.draw_line((LEFT, ry), (RIGHT, ry), color=INK, width=w)
    for x, s in zip((LEFT + 6, 230, 400), ("Room", "Boxes", "Condition")):
        text(p, x, y + 14, s, "hebo", 9)
    survey = [("North hall", "128", "Dry, labelled"), ("East wing", "64", "Two boxes damaged"),
              ("Basement", "212", "Damp corner; boxes"), ("", "", "moved to shelf 4"), ("Annex", "37", "Good")]
    for i, row in enumerate(survey):
        for x, s in zip((LEFT + 6, 230, 400), row):
            if s:
                text(p, x, y + 35 + i * 14, s, size=9)
    y += 35 + len(survey) * 14 - 6
    p.draw_line((LEFT, y), (RIGHT, y), color=INK, width=1.0)
    y += 44
    h2(p, y, "3. Lists in columns and code")
    h3(p, y + 30, "3.1 Two-column list")
    for i, (a, b) in enumerate((("1. Overview", "4. Storage rules"), ("2. Inventory", "5. Transport"),
                                ("3. Labels", "6. Appendix"))):
        text(p, LEFT, y + 54 + i * 16, a)
        text(p, 300, y + 54 + i * 16, b)
    h3(p, y + 120, "3.2 Code and schema blocks")
    for i, s in enumerate(("Box {", "  code", "  place", "  items[]", "}")):
        text(p, LEFT + 6, y + 142 + i * 12, s, "cour", 9, CODE)

    # ---- page 5: figure, two columns ----------------------------------------------------
    p = doc.new_page(width=W, height=H)
    chrome(p, 5)
    h2(p, 80, "4. Figures and columns")
    p.insert_image(pymupdf.Rect(LEFT, 100, LEFT + 300, 250), stream=chart_png())
    text(p, LEFT, 266, "Figure 1. Boxes checked per week during the move.", "heit", 9)
    para(p, 292, "Images are extracted or embedded, and the caption becomes the image description.")
    h3(p, 340, "Left column")
    text(p, GUTTER, 340, "Right column", "hebo", 12.5, ACCENT)
    para(p, 362, "LEFT-START. Text in two columns is read column by column, the whole left "
                 "column first.", right=GUTTER - 24)
    para(p, 362, "RIGHT-START. The right column follows once the left one is finished.",
         x=GUTTER)
    text(p, LEFT, 440, "FULL-WIDTH. A line spanning both columns comes after both of them.")

    # ---- page 6: Korean ---------------------------------------------------------------------
    p = doc.new_page(width=W, height=H)
    chrome(p, 6)
    h2(p, 80, "5. 한국어 문서", KR)
    h3(p, 110, "5.1 줄 끝에서 나뉜 낱말", KR)
    # every line drawn on its own, as some word processors export it
    text(p, LEFT, 134, "보관 담당자는 지난주에 도착한 상자를 모두 열어 안에 든 물건을 목록과 하나씩 차례로 맞추어 ", KR, end=RIGHT)
    text(p, LEFT, 151, "보았고 빠진 물건이 없는지 처음부터 끝까지 다시 확인한 다음 남은 상자를 모두 지하 창고로 옮", KR, end=RIGHT)
    text(p, LEFT, 168, "겼습니다. 단어 사이에서 나뉜 줄은 띄어 쓰고, 낱말 중간에서 나뉜 줄은 붙입니다.", KR)
    text(p, LEFT, 196, "새로 만든 목록 파일의 이름은 지난주 회의에서 여러 담당자들이 모두 함께 정한 대로 창고관리", KR, end=RIGHT)
    text(p, LEFT, 213, "PDF로 정했습니다.", KR)
    h3(p, 248, "5.2 번호 항목", KR)
    # circled numbers from the built-in font: in the Noto subset they share glyphs with ➀➁➂
    for i, (mark, s) in enumerate((("①", " 상자 번호를 확인한다"), ("②", " 목록에 표시한다"), ("③", " 창고로 옮긴다"))):
        text(p, LEFT, 270 + i * 15, mark, "korea")
        text(p, LEFT + 10, 270 + i * 15, s, KR)
    for i, s in enumerate(("가. 큰 상자는 아래 칸에 둔다", "나. 작은 상자는 위 칸에 둔다")):
        text(p, LEFT, 330 + i * 16, s, KR)
    text(p, LEFT, 380, "글꼴이 굵지 않아도 크게 쓰인 짧은 줄은 제목으로 인식합니다.", KR)

    # ---- page 7: mixed-size heading, hidden text, vertical-rules-only table ------------
    p = doc.new_page(width=W, height=H)
    chrome(p, 7)
    # Same-baseline mixed-size heading (17.5pt + 12.5pt -> merged into one ## heading)
    text(p, LEFT, 80, "6.", "hebo", 17.5, ACCENT)
    x_title = LEFT + pymupdf.get_text_length("6.", fontname="hebo", fontsize=17.5) + 4
    text(p, x_title, 80, "Overlaid text and vertical-rule tables", "hebo", 12.5, ACCENT)

    h3(p, 114, "6.1 Hidden text under opaque boxes")
    text(p, LEFT, 136, "DRAFT: obsolete placeholder text hidden beneath a white patch.", size=BODY)
    p.draw_rect(pymupdf.Rect(LEFT - 2, 122, RIGHT, 144), color=None, fill=(1, 1, 1), fill_opacity=1.0)
    y = para(p, 136, "Replacement text drawn on top of an opaque white box is kept, while the "
                     "covered layer underneath is skipped and counted in the summary.")

    h3(p, y + 18, "6.2 Table with vertical rules only")
    y += 34
    vcols = [LEFT, 135, 185, 365, RIGHT]
    rh = 16
    p.draw_line((vcols[0], y + rh), (vcols[-1], y + rh), color=RULE, width=0.8)
    vrows = [
        (["Code"], ["Qty"], ["Item"], ["Location"]),
        (["BX", "401"], ["2"], ["Cedar", "crate"], ["North", "aisle"]),
        (["BX", "402"], ["5"], ["Map", "tube"], ["East", "rack"]),
        (["BX", "403"], ["1"], ["Ledger", "binder"], ["South", "vault"]),
    ]
    for ri, row in enumerate(vrows):
        top = y + ri * rh
        bot = top + rh
        for x in vcols:
            p.draw_line((x, top), (x, bot), color=RULE, width=0.5)
        for ci, parts in enumerate(row):
            xx = vcols[ci] + 6
            for pi, part in enumerate(parts):
                font = "hebo" if ri == 0 else "helv"
                text(p, xx, top + 12, part, font, 9, INK)
                xx += pymupdf.get_text_length(part, fontname=font, fontsize=9) + 5

    y += len(vrows) * rh + 32
    h3(p, y, "6.3 Open-sided table with merged rows")
    y += 16
    oxs = [LEFT, 160, 320, 430, RIGHT]
    oys = [y, y + 22, y + 40, y + 58, y + 76]
    for i in range(4):
        p.draw_rect(pymupdf.Rect(oxs[i], oys[0], oxs[i + 1], oys[1]), color=None, fill=SHADE)
    for x in oxs[1:-1]:
        p.draw_line((x, oys[0]), (x, oys[-1]), color=RULE, width=0.5)
    for ry, w in ((oys[0], 1.4), (oys[1], 1.4), (oys[2], 0.5), (oys[4], 1.4)):
        p.draw_line((oxs[0], ry), (oxs[-1], ry), color=INK if w > 1 else RULE, width=w)
    p.draw_line((oxs[1], oys[3]), (oxs[-1], oys[3]), color=RULE, width=0.5)
    for i, s in enumerate(("Group", "Crate", "Wing", "Count")):
        text(p, oxs[i] + 8, oys[0] + 15, s, "helv", 9, INK)
    for i, s in enumerate(("Priority", "CR-01", "North", "12")):
        text(p, oxs[i] + 8, oys[1] + 13, s, "helv", 9, INK)
    text(p, oxs[0] + 8, oys[3] + 3, "Standard", "helv", 9, INK)
    for ri, vals in ((2, ("CR-02", "East", "24")), (3, ("CR-03", "South", "18"))):
        for ci, s in enumerate(vals, 1):
            text(p, oxs[ci] + 8, oys[ri] + 13, s, "helv", 9, INK)

    # ---- page 8: slide-style boxes ------------------------------------------------------
    p = doc.new_page(width=W, height=H)
    chrome(p, 8)
    h2(p, 80, "7. Slide-style boxes")
    y = para(p, 108, "Presentation exports often place every word on its own without space "
                     "characters and set short notes in boxes side by side. Word gaps become "
                     "spaces again, the boxes are read one at a time, and short lines inside a "
                     "box keep their line breaks.")

    def slide_words(x, yy, words, size):
        """Words placed one by one, 0.3 em apart, with no space characters between them."""
        for w in words:
            text(p, x, yy, w, KR, size)
            x += drawn_width(w, KR, size) + 0.3 * size

    cards = ((["보관", "규칙"], (["무거운", "상자는", "아래"], ["가벼운", "상자는", "위"])),
             (["운반", "순서"], (["입구에서", "먼"], ["칸부터", "채운다"])),
             (["점검", "주기"], (["매주", "월요일"], ["표를", "갱신한다"])))
    cw, gutter = 150, 12
    top = y + 12
    for i, (head, body) in enumerate(cards):
        x0 = LEFT + i * (cw + gutter)
        p.draw_rect(pymupdf.Rect(x0, top, x0 + cw, top + 96), color=RULE, fill=SHADE, width=0.6)
        slide_words(x0 + 12, top + 26, head, 13)
        for j, line in enumerate(body):
            slide_words(x0 + 12, top + 52 + j * 18, line, 10)

    # ---- page 9: zebra table, hairline-rectangle grid, Symbol bullets --------------------
    p = doc.new_page(width=W, height=H)
    chrome(p, 9)
    h2(p, 80, "8. More tables, lists and code")

    h3(p, 112, "8.1 Zebra-striped table without lines")
    zx, zy, zh = (LEFT, 150, 330, RIGHT), 124, 22
    zrows = (("Bay", "Contents", "Checked"), ("A1", "Archive boxes, sealed", "Monday"),
             ("A2", "Map tubes and rolled plans", "Tuesday"), ("B1", "Ledger binders", "Monday"),
             ("B2", "Spare crates, empty", "Friday"))
    for c in range(3):                                   # dark header, one fill per cell
        p.draw_rect(pymupdf.Rect(zx[c], zy, zx[c + 1], zy + zh), color=None, fill=ACCENT)
    for r in range(1, len(zrows)):
        if r % 2 == 0:
            p.draw_rect(pymupdf.Rect(zx[0], zy + r * zh, zx[-1], zy + (r + 1) * zh), color=None, fill=SHADE)
    for r, row in enumerate(zrows):
        for c, s in enumerate(row):
            text(p, zx[c] + 8, zy + r * zh + 15, s, "hebo" if r == 0 else "helv", 9.5,
                 (1, 1, 1) if r == 0 else INK)

    h3(p, 270, "8.2 Table bordered with thin rectangles")
    gx, gy = (LEFT, 160, 360, RIGHT), (284, 306, 328, 350, 372)
    grows = (("Code", "Meaning", "Used for"), ("LG", "Ledger of deliveries", "Audit"),
             ("RT", "Route between depots", "Planning"), ("SL", "Shelf slot", "Lookup"))
    for y in gy:                                         # word-processor style: one piece per cell
        for x0, x1 in zip(gx, gx[1:]):
            p.draw_rect(pymupdf.Rect(x0 + 0.25, y - 0.25, x1 - 0.25, y + 0.25), color=None, fill=INK)
    for x in gx:
        for y0, y1 in zip(gy, gy[1:]):
            p.draw_rect(pymupdf.Rect(x - 0.25, y0, x + 0.25, y0 + 4), color=None, fill=INK)
            p.draw_rect(pymupdf.Rect(x - 0.25, y0 + 4, x + 0.25, y1), color=None, fill=INK)
    for r, row in enumerate(grows):
        for c, s in enumerate(row):
            text(p, gx[c] + 6, gy[r] + 15, s, "hebo" if r == 0 else "helv", 9.5)

    h3(p, 406, "8.3 Symbol-font bullets, hanging indents and a wrapped link")
    y = 430
    for first, rest in (("Check every crate against the ledger before it leaves the bay, and note any",
                         "difference in the margin of the delivery sheet."),
                        ("Return empty crates to bay B2 at the end of the day.", None)):
        p.insert_text((LEFT, y), "·", fontname="symb", fontsize=BODY, color=INK)
        text(p, LEFT + 14, y, first + (" " if rest else ""))
        if rest:
            y += 15
            text(p, LEFT + 14, y, rest)
        y += 20
    p.insert_text((LEFT, y), "·", fontname="symb", fontsize=BODY, color=INK)
    text(p, LEFT + 14, y, "Handbook: https://example.org/warehouse/handbook/receiving-and-dispatch-ch")
    text(p, LEFT + 14, y + 15, "ecklist")

    # ---- page 10: monospace listing, display equation, stacked cards ----------------------
    p = doc.new_page(width=W, height=H)
    chrome(p, 10)
    h3(p, 80, "8.4 Monospace listing")
    y = para(p, 100, "A listing set in a monospace font, one line at a time, becomes a code block "
                     "with its indentation kept.")
    for i, (x, s) in enumerate(((LEFT + 10, "storage/"), (LEFT + 26, "bay_a1.csv"), (LEFT + 26, "bay_a2.csv"),
                                (LEFT + 10, 'count = rows("bay_a1.csv") + rows("bay_a2.csv")'))):
        p.insert_text((x, y + 8 + i * 12), s, fontname="cour", fontsize=9, color=CODE)

    h3(p, y + 80, "8.5 Display equation")
    y = para(p, y + 100, "The load on one shelf is the sum of the crate weights,")
    text(p, 250, y + 6, "L = w1 + w2 + w3,")
    text(p, RIGHT - 18, y + 6, "(1)")
    y = para(p, y + 30, "where each weight is read from the ledger.")

    h3(p, y + 18, "8.6 Stacked cards with number badges")
    y += 34
    for i, (num, title, body) in enumerate((("01", "Receive", "Count the crates and sign the delivery sheet."),
                                            ("02", "Store", "Place each crate in the bay named on its label."),
                                            ("03", "Dispatch", "Check the ledger again before the van leaves."))):
        top = y + i * 52
        p.draw_rect(pymupdf.Rect(LEFT, top, RIGHT, top + 44), color=RULE, fill=(1, 1, 1), width=0.6, radius=0.12)
        p.draw_rect(pymupdf.Rect(LEFT + 10, top + 7, LEFT + 32, top + 27), color=None, fill=SHADE, radius=0.2)
        text(p, LEFT + 14, top + 20, num, "hebo", 9.5, ACCENT)
        text(p, LEFT + 40, top + 20, title, "hebo", 10.5)
        text(p, LEFT + 40, top + 35, body, size=9.5)

    doc.subset_fonts()
    return doc.tobytes(garbage=3, deflate=True)


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "sample.pdf")
    with open(out, "wb") as f:
        f.write(build())
    print("wrote", os.path.normpath(out))
