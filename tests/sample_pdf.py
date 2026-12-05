# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build a synthetic report PDF that exercises every layout feature the converter handles.

Run directly to write tests/sample.pdf (used by the web page's "try a sample" button).
"""
import os

import pymupdf

W, H = 612, 792
BODY = dict(fontname="helv", fontsize=9.5)
LOREM = ("The converter keeps every word of the body text while rebuilding the layout. "
         "Paragraphs that are interrupted by a page break should be joined back together, "
         "and running headers or page numbers should disappear from the output. ")


def _header_footer(page, n):
    page.insert_text((400, 30), "SAMPLE | LAYOUT TEST", fontname="hebo", fontsize=8)
    page.insert_text((530, 765), f"Page {n}", fontname="helv", fontsize=8)


def build() -> bytes:
    doc = pymupdf.open()

    # ---- page 1: cover
    p = doc.new_page(width=W, height=H)
    _header_footer(p, 1)
    p.insert_text((280, 200), "SAMPLE", fontname="hebo", fontsize=15)
    p.insert_text((150, 250), "Layout Preservation Test", fontname="hebo", fontsize=27)
    p.insert_text((150, 285), "for the PDF Converter", fontname="hebo", fontsize=27)
    p.insert_text((200, 330), "A synthetic document used by the test-suite", fontname="heit", fontsize=11)

    # ---- page 2: headings, paragraphs, bullets, call-out
    p = doc.new_page(width=W, height=H)
    _header_footer(p, 2)
    p.insert_text((72, 80), "1. Introduction", fontname="hebo", fontsize=17.5)
    p.insert_text((72, 110), "1.1 Purpose of the sample", fontname="hebo", fontsize=12.5)
    p.insert_textbox(pymupdf.Rect(72, 120, 540, 200), LOREM * 2, **BODY)
    p.insert_htmlbox(pymupdf.Rect(72, 190, 540, 250),
                     "<ul style='font-family:sans-serif;font-size:9.5px'>"
                     "<li>First bullet item about tables.</li>"
                     "<li>Second bullet item about call-outs.</li>"
                     "<li>Third bullet item about code blocks.</li></ul>")
    box = pymupdf.Rect(72, 260, 540, 320)
    p.draw_rect(box, color=None, fill=(0.95, 0.93, 0.88))
    p.insert_text((80, 278), "Key rule", fontname="hebo", fontsize=10)
    p.insert_textbox(pymupdf.Rect(80, 284, 532, 318),
                     "A call-out box becomes a block quote with its title on the first line.", **BODY)
    # paragraph that continues on the next page
    p.insert_textbox(pymupdf.Rect(72, 700, 540, 760),
                     "This paragraph is deliberately split across two pages so that the converter has to",
                     **BODY)

    # ---- page 3: continuation, table, code, image
    p = doc.new_page(width=W, height=H)
    _header_footer(p, 3)
    p.insert_textbox(pymupdf.Rect(72, 60, 540, 90), "join it back into a single paragraph.", **BODY)
    p.insert_text((72, 110), "2. Results", fontname="hebo", fontsize=17.5)
    # table with a shaded header row and grid lines
    cols = [72, 200, 380, 540]
    rows = [130, 150, 175, 200]
    p.draw_rect(pymupdf.Rect(cols[0], rows[0], cols[-1], rows[1]), color=None, fill=(0.15, 0.3, 0.4))
    for y in rows:
        p.draw_line((cols[0], y), (cols[-1], y), width=0.5)
    for x in cols:
        p.draw_line((x, rows[0]), (x, rows[-1]), width=0.5)
    data = [["Feature", "Example", "Markdown result"],
            ["Heading", "Large bold text", "# / ## / ###"],
            ["Table", "Grid with header", "Pipe table"]]
    for r, row in enumerate(data):
        for c, cell in enumerate(row):
            kw = dict(fontname="hebo", fontsize=8, color=(1, 1, 1)) if r == 0 else dict(fontname="helv", fontsize=8)
            p.insert_text((cols[c] + 5, rows[r] + 13), cell, **kw)
    p.insert_text((72, 240), "2.1 Example schema", fontname="hebo", fontsize=12.5)
    code = ["Record {", "  id", "  name", "  values[]", "}"]
    for i, line in enumerate(code):
        p.insert_text((80, 260 + i * 11), line, fontname="cour", fontsize=8.5, color=(0.2, 0.2, 0.4))
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 40), False)
    pix.set_rect(pix.irect, (40, 90, 160))
    p.insert_image(pymupdf.Rect(72, 340, 252, 460), pixmap=pix)
    p.insert_text((72, 475), "Figure 1. A solid blue test image.", fontname="heit", fontsize=8)
    return doc.tobytes()


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "sample.pdf")
    with open(out, "wb") as f:
        f.write(build())
    print("wrote", os.path.normpath(out))
