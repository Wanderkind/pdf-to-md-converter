# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build a synthetic Korean PDF in the style of word-processor exports.

All text is invented for the tests. It exercises:
* every line stored on its own (like some word processors' PDF export);
* lines wrapped inside a word, where no trailing space is kept, and wrapped at a word
  boundary, where the trailing space is kept;
* a paragraph continuing on the next page;
* enumerated items inside one text block;
* headings set in a larger but non-bold font;
* a title drawn twice, as a grey drop shadow and in black;
* a running page footer.
"""
import pymupdf

FONT = "korea"
BODY = 10
X0 = 60


def _line(page, y, text, size=BODY, color=(0, 0, 0), x=X0):
    page.insert_text((x, y), text, fontname=FONT, fontsize=size, color=color)


def build() -> bytes:
    doc = pymupdf.open()
    width = pymupdf.Font(FONT).text_length

    # page 1 ------------------------------------------------------------------
    p = doc.new_page(width=595, height=842)
    title = "주간 소식지 예시"
    _line(p, 61, title, 16, color=(0.75, 0.75, 0.75), x=201)   # drop shadow
    _line(p, 60, title, 16, x=200)
    _line(p, 110, "봄 소식", 13)

    # one paragraph, every line drawn separately
    para = [
        "오늘 아침에는 도서관 앞 작은 공원에서 열린 장터를 둘러보았습니다. 갓 구운 ",   # word boundary
        "빵과 손수 기른 채소를 파는 가게가 많아서 사람들이 길게 줄을 서서 기다리",      # inside a word
        "고 있었습니다.",
    ]
    assert abs(width(para[0], fontsize=BODY) - width(para[1], fontsize=BODY)) < 2 * BODY
    for i, text in enumerate(para):
        _line(p, 140 + i * 15, text)

    _line(p, 200, "장바구니에 담은 물건:")
    p.insert_textbox(pymupdf.Rect(X0, 210, 400, 290), "① 사과\n② 배\n③ 당근\n④ 귤",
                     fontname=FONT, fontsize=BODY)
    _line(p, 300, "모두 네 가지입니다.")

    # a paragraph that runs over to the next page, broken inside a word
    _line(p, 760, "이 문단은 일부러 두 쪽에 걸쳐 쓰였으며 다음 쪽 첫 줄로 자연스럽게 이어지")
    _line(p, 815, "- 1 -", 9, x=285)

    # page 2 ------------------------------------------------------------------
    p = doc.new_page(width=595, height=842)
    _line(p, 60, "는 문장으로 끝납니다.")
    _line(p, 100, "여름 소식", 13)
    _line(p, 130, "짧은 문장 하나로 이루어진 마지막 문단입니다.")
    _line(p, 815, "- 2 -", 9, x=285)
    return doc.tobytes()
