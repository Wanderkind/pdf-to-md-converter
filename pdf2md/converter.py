# SPDX-License-Identifier: AGPL-3.0-or-later
"""Layout-preserving PDF -> Markdown conversion built on PyMuPDF.

The converter keeps every word of the body text and rebuilds the visual
structure of a typical report PDF as Markdown:

* heading levels inferred from font sizes, with a centred cover page;
* tables rebuilt cell by cell (wrapped cell text, split header cells,
  header-less key/value tables, tables continued across pages);
* shaded call-out boxes as block quotes, bullets, numbered lists;
* pseudo-code / schema blocks as fenced code with indentation;
* two-column lists (e.g. a contents page) as tables;
* paragraphs split by page or column breaks joined back together, including
  documents that store every line separately and CJK text wrapped mid-word;
* enumerated lines (circled numbers, 1., 가., bullets) kept on their own lines;
* running headers / footers / page numbers and drop-shadow duplicates removed;
* Wingdings / Symbol font codes mapped to Unicode;
* images extracted to an asset folder or embedded as base64 data URIs.

The module depends only on PyMuPDF and the standard library so that it can
also run in the browser under Pyodide.
"""
from __future__ import annotations

import base64
import collections
import io
import re
import zipfile
from dataclasses import dataclass, field

import pymupdf

__all__ = ["Options", "Result", "convert", "convert_file"]

WHITE = 0xFFFFFF
BULLETS = "•▪●◦‣"
_BULLET_RE = re.compile(rf"^\s*[{BULLETS}]\s*")

# CJK scripts are written without spaces inside words and are usually wrapped mid-word.
_CJK = "ᄀ-ᇿ぀-ヿ㄰-㆏㐀-䶿一-鿿가-힣豈-﫿"
_CJK_END = re.compile(f"[{_CJK}]$")
_CJK_START = re.compile(f"^[{_CJK}]")
# A line starting with one of these begins a new item (unless the previous line was a full-width wrap).
_ITEM_RE = re.compile(
    "^\\s*(?:[①-⓿❶-➓㈀-㉟]"       # circled / parenthesised numbers & letters
    "|\\(?\\d{1,2}[.)]\\s"                                     # 1.  1)  (1)
    "|\\(?[가나다라마바사아자차카타파하][.)]\\s"  # 가. 나. … 하.
    f"|[{BULLETS}※]"                                      # bullets, reference mark
    "|[-–]\\s)")
_NUM_ITEM_RE = re.compile(r"^(?:\d{1,2}\. |- )")             # Markdown list items

# Pictograph fonts store symbols under single-byte codes; map the common ones to Unicode.
_WINGDINGS = {
    0x4A: "☺", 0x4C: "☹", 0x6C: "●", 0x6D: "❍", 0x6E: "■", 0x6F: "□", 0x71: "❑", 0x72: "❒",
    0x73: "⬧", 0x74: "⧫", 0x75: "◆", 0x76: "❖", 0x77: "⬥", 0x78: "⌧", 0x7A: "⌘", 0x7B: "❀",
    0x7C: "✿", 0x7D: "❝", 0x7E: "❞", 0x80: "⓪", 0x81: "①", 0x82: "②", 0x83: "③", 0x84: "④",
    0x85: "⑤", 0x86: "⑥", 0x87: "⑦", 0x88: "⑧", 0x89: "⑨", 0x8A: "⑩", 0x8B: "⓿", 0x8C: "❶",
    0x8D: "❷", 0x8E: "❸", 0x8F: "❹", 0x90: "❺", 0x91: "❻", 0x92: "❼", 0x93: "❽", 0x94: "❾",
    0x95: "❿", 0x9E: "·", 0x9F: "•", 0xA0: "▪", 0xA1: "○", 0xA4: "◉", 0xA5: "◎", 0xA7: "▪",
    0xA8: "◻", 0xAA: "✦", 0xAB: "★", 0xAC: "✶", 0xAD: "✴", 0xAE: "✹", 0xAF: "✵", 0xD8: "➢",
    0xE8: "➔", 0xEF: "⇦", 0xF0: "⇨", 0xF1: "⇧", 0xF2: "⇩", 0xFB: "✗", 0xFC: "✓", 0xFD: "☒",
    0xFE: "☑",
}
_SYMBOL = {
    0x22: "∀", 0x24: "∃", 0x27: "∋", 0x2A: "∗", 0x2D: "−", 0x40: "≅",
    0x41: "Α", 0x42: "Β", 0x43: "Χ", 0x44: "Δ", 0x45: "Ε", 0x46: "Φ", 0x47: "Γ", 0x48: "Η",
    0x49: "Ι", 0x4B: "Κ", 0x4C: "Λ", 0x4D: "Μ", 0x4E: "Ν", 0x4F: "Ο", 0x50: "Π", 0x51: "Θ",
    0x52: "Ρ", 0x53: "Σ", 0x54: "Τ", 0x55: "Υ", 0x57: "Ω", 0x58: "Ξ", 0x59: "Ψ", 0x5A: "Ζ",
    0x5C: "∴", 0x5E: "⊥", 0x61: "α", 0x62: "β", 0x63: "χ", 0x64: "δ", 0x65: "ε", 0x66: "φ",
    0x67: "γ", 0x68: "η", 0x69: "ι", 0x6B: "κ", 0x6C: "λ", 0x6D: "μ", 0x6E: "ν", 0x6F: "ο",
    0x70: "π", 0x71: "θ", 0x72: "ρ", 0x73: "σ", 0x74: "τ", 0x75: "υ", 0x77: "ω", 0x78: "ξ",
    0x79: "ψ", 0x7A: "ζ", 0x7E: "∼", 0xA3: "≤", 0xA5: "∞", 0xAB: "↔", 0xAC: "←", 0xAD: "↑",
    0xAE: "→", 0xAF: "↓", 0xB0: "°", 0xB1: "±", 0xB3: "≥", 0xB4: "×", 0xB5: "∝", 0xB6: "∂",
    0xB7: "•", 0xB8: "÷", 0xB9: "≠", 0xBA: "≡", 0xBB: "≈", 0xBC: "…", 0xC5: "⊕", 0xC6: "∅",
    0xC7: "∩", 0xC8: "∪", 0xCC: "⊂", 0xCE: "∈", 0xD1: "∇", 0xD6: "√", 0xD7: "⋅", 0xD8: "¬",
    0xD9: "∧", 0xDA: "∨", 0xDB: "⇔", 0xDC: "⇐", 0xDE: "⇒", 0xE5: "∑", 0xF2: "∫",
}


def map_symbol_font(font: str, text: str) -> str:
    """Translate single-byte codes of Wingdings / Symbol fonts to the Unicode they depict.
    Characters that were already extracted as proper Unicode are left alone."""
    f = font.lower()
    if re.search(r"wingdings(?![\s_-]*[23])", f):
        table = _WINGDINGS
    elif f.split("+")[-1].startswith("symbol"):
        table = _SYMBOL
    else:
        return text
    return "".join(table.get(ord(ch), ch) if ord(ch) < 0x100 else ch for ch in text)


@dataclass
class Options:
    embed_images: bool = False          # data URIs instead of an asset folder
    asset_dir: str = "assets"           # folder name used for extracted images
    page_markers: bool = True           # <!-- Page N --> comments
    merge_split_tables: bool = True     # join a table continued on the next page
    drop_running_text: bool = True      # drop running headers/footers/page numbers


@dataclass
class Result:
    markdown: str
    assets: dict = field(default_factory=dict)      # relative path -> bytes
    warnings: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    omitted: list = field(default_factory=list)     # text dropped on purpose (repeated table headers)

    def to_zip(self, md_name: str = "document.md") -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(md_name, self.markdown)
            for path, data in self.assets.items():
                z.writestr(path, data)
        return buf.getvalue()


# --------------------------------------------------------------------------- helpers

def _is_bold(sp) -> bool:
    return "bold" in sp["font"].lower() or bool(sp["flags"] & 16)


def _is_italic(sp) -> bool:
    f = sp["font"].lower()
    return "italic" in f or "oblique" in f or bool(sp["flags"] & 2)


def _style(sp) -> str:
    return ("B" if _is_bold(sp) else "") + ("I" if _is_italic(sp) else "")


def _line_text(line) -> str:
    return "".join(sp["text"] for sp in line["spans"])


def _nonblank_spans(lines):
    return [sp for l in lines for sp in l["spans"] if sp["text"].strip()]


def _inside(b, r, tol=2.0) -> bool:
    return b[0] >= r[0] - tol and b[1] >= r[1] - tol and b[2] <= r[2] + tol and b[3] <= r[3] + tol


def _center_in(b, r) -> bool:
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return r[0] <= cx <= r[2] and r[1] <= cy <= r[3]


def _norm_running(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\d+", "#", text.strip().lower()))


def _joins_without_space(prev: str) -> bool:
    """A wrapped line ending in a hyphen, dash or slash continues without a space."""
    return (prev.endswith("-") and not prev.endswith(" -") and not prev.endswith("--")) \
        or prev.endswith("—") or (prev.endswith("/") and not prev.endswith(" /"))


def _wrap_sep(prev_text: str, next_text: str, midword_ok: bool) -> str:
    """Separator for joining a wrapped line to the next one.

    ``midword_ok`` says the previous line is a full-width wrap in a document that keeps
    trailing spaces at word boundaries: then a missing space between two CJK characters
    means the line was broken inside a word."""
    prev = prev_text.rstrip()
    if _joins_without_space(prev) or prev_text != prev:
        return ""
    if midword_ok and _CJK_END.search(prev) and _CJK_START.match(next_text.lstrip()):
        return ""
    return " "


def spans_to_md(lines, markup: bool = True, midword=None) -> str:
    """Join the spans of wrapped lines into one string with bold/italic markup.

    ``midword(line)`` tells whether a line may end inside a CJK word (see _wrap_sep)."""
    runs: list[list[str]] = []
    for li, line in enumerate(lines):
        if li > 0 and runs:
            prev = runs[-1][0].rstrip()
            ok = bool(midword and midword(lines[li - 1]))
            if _joins_without_space(prev):
                runs[-1][0] = prev
            elif not runs[-1][0].endswith(" "):
                runs[-1][0] += _wrap_sep(runs[-1][0], _line_text(line), ok)
        for sp in line["spans"]:
            t, s = sp["text"], _style(sp)
            if not t:
                continue
            if not t.strip() and runs:
                runs[-1][0] += t
                continue
            if runs and runs[-1][1] == s:
                runs[-1][0] += t
            else:
                runs.append([t, s])
    out = ""
    for t, s in runs:
        if not markup or not s or not t.strip():
            out += t
            continue
        lead = t[: len(t) - len(t.lstrip())]
        trail = t[len(t.rstrip()):]
        m = {"B": "**", "I": "*", "BI": "***"}[s]
        out += f"{lead}{m}{t.strip()}{m}{trail}"
    out = re.sub(r"<(?=[A-Za-z/!?])", r"\\<", out)       # PDF text that would read as an HTML tag
    return re.sub(r"[ \t]+", " ", out).strip()


def _esc_cell(t: str) -> str:
    return t.replace("|", r"\|")


# --------------------------------------------------------------------------- document analysis

def _luminance(color: int) -> float:
    r, g, b = (color >> 16) & 255, (color >> 8) & 255, color & 255
    return 0.299 * r + 0.587 * g + 0.114 * b


class _Doc:
    def __init__(self, doc: pymupdf.Document, opts: Options):
        self.doc = doc
        self.opts = opts
        self.pages = [p.get_text("dict", flags=pymupdf.TEXT_PRESERVE_IMAGES) for p in doc]
        self._normalize()
        self.running = self._find_running() if opts.drop_running_text else set()
        self._measure_pages()
        self._analyze_fonts()

    # ---- clean-up of the extracted text, applied before anything else reads it
    def _normalize(self):
        for d in self.pages:
            seen = collections.defaultdict(list)       # text -> [(block, line)]
            drop = set()
            for b in d["blocks"]:
                if b["type"]:
                    continue
                for l in b["lines"]:
                    for sp in l["spans"]:
                        sp["text"] = map_symbol_font(sp["font"], sp["text"])
                    t = _line_text(l).strip()
                    if not t:
                        continue
                    # drop-shadow / double-struck text: the same line drawn twice, slightly offset
                    for ob, ol in seen[t]:
                        if id(ol) in drop:
                            continue
                        size = max(sp["size"] for sp in l["spans"])
                        if abs(ol["bbox"][0] - l["bbox"][0]) <= max(2.5, 0.25 * size) \
                                and abs(ol["bbox"][1] - l["bbox"][1]) <= max(2.5, 0.25 * size):
                            ca, cb = ol["spans"][0]["color"], l["spans"][0]["color"]
                            lighter = ol if _luminance(ca) > _luminance(cb) else l
                            drop.add(id(lighter))
                            if ca == cb:                         # same colour: faux bold
                                for sp in (l if lighter is ol else ol)["spans"]:
                                    sp["flags"] |= 16
                            break
                    seen[t].append((b, l))
            if drop:
                for b in d["blocks"]:
                    if not b["type"]:
                        b["lines"] = [l for l in b["lines"] if id(l) not in drop]
                d["blocks"] = [b for b in d["blocks"] if b["type"] or b["lines"]]

    def _measure_pages(self):
        """Right edge of the text area per page, characters per page, and whether wrapped
        lines keep their trailing space at word boundaries (needed for CJK joining)."""
        self.right, self.page_chars = [], []
        kept = total = 0
        for page, d in zip(self.doc, self.pages):
            lines = [l for b in d["blocks"] if not b["type"] for l in b["lines"]
                     if _line_text(l).strip() and not self.is_running(page, l)]
            self.right.append(max((l["bbox"][2] for l in lines), default=page.rect.width))
            self.page_chars.append(sum(len(_line_text(l).strip()) for l in lines))
            for a, b in zip(lines, lines[1:]):
                size = max(sp["size"] for sp in a["spans"])
                if self._is_full(len(self.right) - 1, a) and 0 <= b["bbox"][1] - a["bbox"][3] < size \
                        and abs(b["bbox"][0] - a["bbox"][0]) < 3 * size:
                    total += 1
                    kept += _line_text(a) != _line_text(a).rstrip()
        self.wrap_kept = total == 0 or kept / total >= 0.1

    def _is_full(self, pno, line) -> bool:
        size = max((sp["size"] for sp in line["spans"]), default=10)
        return line["bbox"][2] >= self.right[pno] - 2 * size

    def midword(self, pno):
        """Callable telling whether a line on page ``pno`` may end inside a CJK word."""
        return lambda line: self.wrap_kept and self._is_full(pno, line)

    def _find_running(self) -> set:
        n = len(self.doc)
        if n < 2:
            return set()
        counts = collections.Counter()
        for page, d in zip(self.doc, self.pages):
            h = page.rect.height
            seen = set()
            for b in d["blocks"]:
                if b["type"]:
                    continue
                for l in b["lines"]:
                    t = _line_text(l)
                    if t.strip() and (l["bbox"][3] < h * 0.08 or l["bbox"][1] > h * 0.92):
                        seen.add(_norm_running(t))
            counts.update(seen)
        return {k for k, v in counts.items() if v >= max(2, 0.5 * n)}

    def is_running(self, page, line) -> bool:
        if not self.running:
            return False
        h = page.rect.height
        if not (line["bbox"][3] < h * 0.08 or line["bbox"][1] > h * 0.92):
            return False
        return _norm_running(_line_text(line)) in self.running

    def _analyze_fonts(self):
        chars = collections.Counter()
        sig = collections.Counter()
        heads = collections.defaultdict(set)
        for pno, (page, d) in enumerate(zip(self.doc, self.pages)):
            for b in d["blocks"]:
                if b["type"]:
                    continue
                for l in b["lines"]:
                    sps = [sp for sp in l["spans"] if sp["text"].strip()]
                    if not sps or self.is_running(page, l):
                        continue
                    for sp in sps:
                        n = len(sp["text"].strip())
                        chars[round(sp["size"] * 2) / 2] += n
                        sig[(sp["font"], sp["color"])] += n
        self.body_size = chars.most_common(1)[0][0] if chars else 10.0
        self.body_sig = sig.most_common(1)[0][0] if sig else ("", 0)
        for pno, (page, d) in enumerate(zip(self.doc, self.pages)):
            for b in d["blocks"]:
                if b["type"]:
                    continue
                for l in b["lines"]:
                    size = self._heading_size([l])
                    if size is not None:
                        heads[size].add(pno)
        # sizes within 10% of each other form one level, except sizes used only on page 1
        clusters: list[list[float]] = []
        for s in sorted(heads, reverse=True):
            prev = clusters[-1] if clusters else None
            if prev and prev[-1] / s <= 1.1 and heads[s] != {0} and heads[prev[-1]] != {0}:
                prev.append(s)
            else:
                clusters.append([s])
        pages_of = [set().union(*(heads[s] for s in c)) for c in clusters]
        self.levels: dict[float, int] = {}
        title = 0 if clusters and pages_of[0] == {0} else None
        self.title_size = clusters[0][0] if title is not None else None
        lvl = 2 if title is not None else 1
        for ci, c in enumerate(clusters):
            if ci == title:
                level = 1
            elif title is not None and pages_of[ci] == {0}:
                level = 0                     # cover-page label: rendered bold
            else:
                level = min(lvl, 6)
                lvl += 1
            for s in c:
                self.levels[s] = level
        # a cover page holds the title and little else
        rest = sorted(self.page_chars[1:])
        median = rest[len(rest) // 2] if rest else 0
        self.has_cover = self.title_size is not None and bool(rest) and self.page_chars[0] < 0.4 * median

    def _heading_size(self, lines):
        """Rounded font size if the line(s) look like a heading, else None.
        Bold text larger than the body counts; so does short, clearly larger, upright text
        (some fonts have no bold weight)."""
        sps = _nonblank_spans(lines)
        if not sps:
            return None
        size = max(s["size"] for s in sps)
        if size <= self.body_size * 1.1:
            return None
        if not all(_is_bold(s) for s in sps):
            text = "".join(_line_text(l) for l in lines).strip()
            if any(_is_italic(s) for s in sps) or size < self.body_size * 1.2 \
                    or len(text) > 60 or re.search(r"[.,;:]$", text):
                return None
        return round(size * 2) / 2

    def heading_level(self, line_or_lines):
        lines = line_or_lines if isinstance(line_or_lines, list) else [line_or_lines]
        size = self._heading_size(lines)
        return None if size is None else self.levels.get(size)


# --------------------------------------------------------------------------- tables

def _extract_table(page, t, spans):
    """Rebuild one table from word positions. Returns (rows, header, region) or None."""
    x0, y0, x1, y1 = t.bbox
    best = max(([c for c in r.cells if c and c[2] - c[0] > 15] for r in t.rows), key=len, default=[])
    if not best:
        return None
    cols = sorted(c[0] for c in best)
    if len(cols) < 2:
        return None          # a single shaded box is a call-out, not a table
    # Unshaded/unruled columns are sometimes left out of the detected grid: adopt text
    # lines that sit directly to the right of the table on its rows as an extra column.
    right = [w for w in page.get_text("words")
             if x1 - 2 <= w[0] < x1 + 120 and y0 <= (w[1] + w[3]) / 2 <= y1]
    if right:
        cols.append(min(w[0] for w in right) - 2)
        x1 = max(x1, max(w[2] for w in right))
    words = [w for w in page.get_text("words")
             if w[2] > x0 and w[0] < x1 and w[3] > y0 + 1 and w[1] < y1 - 1]
    if not words:
        return None

    def col_of(w):
        return max((i for i, c in enumerate(cols) if c - 6 <= w[0]), default=0)

    def span_of(w):
        cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        for sp in spans:
            b = sp["bbox"]
            if b[0] - 1 <= cx <= b[2] + 1 and b[1] - 1 <= cy <= b[3] + 1:
                return sp
        return None

    # visual lines per column: (column, block, line)
    vlines = collections.defaultdict(list)
    for w in words:
        vlines[(col_of(w), w[5], w[6])].append(w)
    items = []
    for (ci, _, _), ws in vlines.items():
        ws.sort(key=lambda w: w[0])
        items.append((min(w[1] for w in ws), max(w[3] for w in ws), ci, ws))
    items.sort(key=lambda it: (it[0], it[2]))

    # rows = clusters of vertically overlapping / touching lines
    rows, cur, cur_y1 = [], [], None
    for it in items:
        if cur and it[0] > cur_y1 + 3:
            rows.append(cur)
            cur = []
        cur.append(it)
        cur_y1 = it[1] if len(cur) == 1 else max(cur_y1, it[1])
    if cur:
        rows.append(cur)

    def cell_text(cell_items):
        text, allbold, white, n = "", True, True, 0
        for it in sorted(cell_items, key=lambda it: it[0]):
            line = " ".join(w[4] for w in it[3])
            if not text:
                text = line
            elif _joins_without_space(text):
                text += line
            else:
                text += " " + line
            for w in it[3]:
                sp = span_of(w)
                n += 1
                allbold &= bool(sp and _is_bold(sp))
                white &= bool(sp and sp["color"] == WHITE)
        return text, (allbold and n > 0), (white and n > 0)

    grid = []
    for r in rows:
        per_col = collections.defaultdict(list)
        for it in r:
            per_col[it[2]].append(it)
        grid.append([cell_text(per_col.get(i, [])) for i in range(len(cols))])

    first = [c for c in grid[0] if c[0]]
    header = bool(first) and len(grid) > 1 and all(c[1] or c[2] for c in first) \
        and len(first) >= max(1, len(cols) - 1)
    out_rows = []
    for ri, r in enumerate(grid):
        cells = []
        for text, bold, _ in r:
            text = _esc_cell(text)
            if text and (bold or (header and ri == 0)):
                text = f"**{text}**"
            cells.append(text)
        out_rows.append(cells)
    region = (x0, min(y0, min(w[1] for w in words)), x1, max(y1, max(w[3] for w in words)))
    return out_rows, header, region


def _table_md(rows, header) -> str:
    n = len(rows[0])
    lines = []
    body = rows
    if header:
        lines.append("| " + " | ".join(rows[0]) + " |")
        body = rows[1:]
    else:
        lines.append("|" + " |" * n)
    lines.append("|" + "|".join(["---"] * n) + "|")
    lines += ["| " + " | ".join(r) + " |" for r in body]
    return "\n".join(lines)


# --------------------------------------------------------------------------- block classification

def _segments(line, gap):
    """Split a line into column segments wherever spans are separated by a wide gap."""
    segs, cur, last_x1 = [], [], None
    for sp in line["spans"]:
        if not sp["text"].strip():
            continue
        if cur and sp["bbox"][0] - last_x1 > gap:
            segs.append(cur)
            cur = []
        cur.append(sp)
        last_x1 = sp["bbox"][2]
    if cur:
        segs.append(cur)
    return segs


def _visual_rows(lines, gap):
    """Group lines sharing a baseline; return [(y, [segment spans, ...]), ...] ordered top-down."""
    rows = []
    for l in sorted(lines, key=lambda l: (l["bbox"][1], l["bbox"][0])):
        if rows and abs(rows[-1][0] - l["bbox"][1]) < 2:
            rows[-1][1].append(l)
        else:
            rows.append([l["bbox"][1], [l]])
    out = []
    for y, ls in rows:
        segs = [s for l in sorted(ls, key=lambda l: l["bbox"][0]) for s in _segments(l, gap)]
        merged = []
        for s in segs:
            if merged and s[0]["bbox"][0] - merged[-1][-1]["bbox"][2] <= gap:
                merged[-1] = merged[-1] + s
            else:
                merged.append(s)
        out.append((y, merged))
    return out


def _looks_like_code(D: _Doc, lines) -> bool:
    texts = [_line_text(l).strip() for l in lines if _line_text(l).strip()]
    if len(texts) < 3 or any(_BULLET_RE.match(t) for t in texts):
        return False
    if sum(len(t) for t in texts) / len(texts) > 40:
        return False
    if any(t.endswith(".") for t in texts):
        return False
    sps = _nonblank_spans(lines)
    return all((sp["font"], sp["color"]) != D.body_sig for sp in sps)


def _code_md(lines) -> str:
    minx = min(l["bbox"][0] for l in lines)
    out = []
    prev = None
    for l in lines:
        raw = _line_text(l).rstrip()
        if not raw.strip():
            continue
        size = max((sp["size"] for sp in l["spans"]), default=9)
        if prev is not None and l["bbox"][1] - prev["bbox"][3] > size * 0.6:
            out.append("")                                  # vertical gap = blank line
        prev = l
        lead = len(raw) - len(raw.lstrip())
        indent = lead + round((l["bbox"][0] - minx) / (size * 0.5))
        out.append(" " * indent + raw.strip())
    return "\n".join(out)


def _para_md(lines, midword=None) -> str:
    lines = [l for l in lines if _line_text(l).strip()]
    first_bold = lines and all(_is_bold(sp) for sp in lines[0]["spans"] if sp["text"].strip())
    second_bold = len(lines) > 1 and all(_is_bold(sp) for sp in lines[1]["spans"] if sp["text"].strip())
    if len(lines) > 1 and first_bold and not second_bold:
        text = spans_to_md(lines[:1]) + "\n" + spans_to_md(lines[1:], midword=midword)   # call-out title
    else:
        text = spans_to_md(lines, midword=midword)
    if re.match(rf"^(\*+)?\s*[{BULLETS}]", text):
        parts = [p.strip() for p in re.split(rf"\s*[{BULLETS}]\s*", text) if p.strip()]
        text = "\n".join("- " + p for p in parts)
    elif re.match(r"^1\. ", text) and re.search(r" 2\. [A-Z]", text):
        text = re.sub(r" (?=\d+\. [A-Z])", "\n", text)
    return text


def _split_items(D: "_Doc", pno: int, lines):
    """Split a block's lines where a line starts with an item marker (①, 1., 가., •, …) and the
    previous line ended early. After a full-width line the marker is just a wrapped word."""
    groups = [[lines[0]]]
    for prev, line in zip(lines, lines[1:]):
        if _ITEM_RE.match(_line_text(line)) and not D._is_full(pno, prev):
            groups.append([line])
        else:
            groups[-1].append(line)
    return groups


def _merge_wrapped_blocks(D: "_Doc", pno: int, blocks, fills, regions):
    """Some writers store every line as its own block. Re-join a block to the previous one when
    the previous one ends with a full-width line and this one continues it directly below."""
    def last(b):
        return [l for l in b["lines"] if _line_text(l).strip()][-1]

    def first(b):
        return [l for l in b["lines"] if _line_text(l).strip()][0]

    def boxes(b):
        return frozenset(i for i, f in enumerate(fills) if _inside(b["bbox"], f))

    out = []
    for b in blocks:
        prev = out[-1] if out else None
        if b["type"] == 0 and prev is not None and prev["type"] == 0 \
                and any(_line_text(l).strip() for l in b["lines"]) \
                and any(_line_text(l).strip() for l in prev["lines"]) \
                and not any(_center_in(x["bbox"], g) for x in (b, prev) for g in regions):
            pl, nl = last(prev), first(b)
            size = max(sp["size"] for sp in pl["spans"])
            nsize = max(sp["size"] for sp in nl["spans"])
            left = min(l["bbox"][0] for l in prev["lines"] if _line_text(l).strip())
            ends_sentence = re.search(r"[.!?。！？][\"'”’)\]]*\s*$", _line_text(pl))
            if D._is_full(pno, pl) and not ends_sentence and abs(size - nsize) < 0.6 \
                    and 0 <= nl["bbox"][1] - pl["bbox"][3] < 0.8 * size \
                    and abs(nl["bbox"][0] - left) <= 3 \
                    and D.heading_level(pl) == D.heading_level(nl) and boxes(prev) == boxes(b):
                bb = prev["bbox"]
                out[-1] = dict(prev, lines=prev["lines"] + b["lines"],
                               bbox=(min(bb[0], b["bbox"][0]), bb[1], max(bb[2], b["bbox"][2]), b["bbox"][3]))
                continue
        out.append(b)
    return out


# --------------------------------------------------------------------------- conversion

def convert(pdf_bytes: bytes, options: Options | None = None) -> Result:
    opts = options or Options()
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    D = _Doc(doc, opts)
    res = Result(markdown="")
    blocks: list[dict] = []          # rendered in order at the end
    figno = 0

    for pno, (page, d) in enumerate(zip(doc, D.pages)):
        items = []
        spans = [sp for b in d["blocks"] if not b["type"] for l in b["lines"] for sp in l["spans"]]
        tables, regions = [], []
        try:
            found = page.find_tables().tables
        except Exception as e:  # pragma: no cover - defensive
            found = []
            res.warnings.append(f"page {pno + 1}: table detection failed ({e})")
        for t in found:
            got = _extract_table(page, t, spans)
            if not got:
                continue
            rows, header, region = got
            regions.append(region)
            items.append(dict(kind="table", y=region[1], x=region[0], rows=rows, header=header))

        fills = []
        for dr in page.get_drawings():
            r = dr["rect"]
            if dr.get("fill") is not None and r.width > 200 and r.height > 25 \
                    and r.width * r.height < 0.6 * page.rect.width * page.rect.height \
                    and not any(_inside(tuple(r), g) for g in regions):
                fills.append(tuple(r))

        gap = max(30.0, D.body_size * 3)
        midword = D.midword(pno)
        for b in _merge_wrapped_blocks(D, pno, d["blocks"], fills, regions):
            bb = b["bbox"]
            if b["type"] == 1:
                figno += 1
                ext = b.get("ext", "png")
                items.append(dict(kind="image", y=bb[1], x=bb[0], n=figno, ext=ext, data=b["image"], page=pno + 1))
                continue
            lines = [l for l in b["lines"]
                     if _line_text(l).strip() and not D.is_running(page, l)
                     and not any(_center_in(l["bbox"], g) for g in regions)]
            if not lines:
                continue
            callout = any(_inside(bb, f) for f in fills)
            # multi-column rows: text on one baseline separated by wide gaps (e.g. a contents list)
            vrows = _visual_rows(lines, gap)
            if not callout and all(len(cells) >= 2 for _, cells in vrows):
                for y, cells in vrows:
                    items.append(dict(kind="cols", y=y, x=bb[0],
                                      cells=[_esc_cell(spans_to_md([{"spans": c}])) for c in cells]))
                continue
            # split the block into runs of lines that share the same heading level
            groups = []
            for l in lines:
                lv = D.heading_level(l)
                if groups and groups[-1][0] == lv:
                    groups[-1][1].append(l)
                else:
                    groups.append([lv, [l]])
            for lv, gl in groups:
                y, x = gl[0]["bbox"][1], gl[0]["bbox"][0]
                if lv is not None:
                    items.append(dict(kind="heading", y=y, x=x, level=lv,
                                      text=spans_to_md(gl, markup=False, midword=midword), callout=callout))
                elif not callout and _looks_like_code(D, gl):
                    items.append(dict(kind="code", y=y, x=x, text=_code_md(gl)))
                else:
                    prev_item = None
                    for part in _split_items(D, pno, gl):
                        text = _para_md(part, midword)
                        last = part[-1]
                        # consecutive Markdown list items ("1." / "-") stay together as one list
                        pm = prev_item and _NUM_ITEM_RE.match(prev_item["text"].split("\n")[-1])
                        tm = _NUM_ITEM_RE.match(text)
                        if pm and tm and (pm.group(0) == "- ") == (tm.group(0) == "- "):
                            prev_item["text"] += "\n" + text
                            prev_item.update(y1=last["bbox"][3], end_full=D._is_full(pno, last),
                                             end_space=_line_text(last) != _line_text(last).rstrip())
                            continue
                        prev_item = dict(kind="callout" if callout else "para", y=part[0]["bbox"][1],
                                         x=part[0]["bbox"][0], text=text, y1=last["bbox"][3],
                                         end_full=D._is_full(pno, last),
                                         end_space=_line_text(last) != _line_text(last).rstrip())
                        items.append(prev_item)

        items.sort(key=lambda it: (round(it["y"]), it["x"]))
        if opts.page_markers:
            blocks.append(dict(kind="marker", text=f"<!-- Page {pno + 1} -->", page=pno + 1))
        for i, it in enumerate(items):
            it["page"] = pno + 1
            it["first_on_page"] = i == 0
            blocks.append(it)

    blocks = _postprocess(blocks, D, opts, res)
    res.markdown = _render(blocks, D, opts, res)
    res.stats = verify(pdf_bytes, res.markdown, D, omitted=res.omitted)
    res.stats["pages"] = len(doc)
    res.stats["images"] = figno
    res.stats["tables"] = sum(1 for b in blocks if b["kind"] == "table")
    return res


def _prev_content(out):
    for j in range(len(out) - 1, -1, -1):
        if out[j]["kind"] != "marker":
            return j
    return None


def _postprocess(blocks, D: _Doc, opts: Options, res: Result):
    out: list[dict] = []
    for b in blocks:
        j = _prev_content(out)
        prev = out[j] if j is not None else None
        moved = out[j + 1:] if j is not None else []
        # table continued from the previous page
        if b["kind"] == "table" and prev and prev["kind"] == "table" and opts.merge_split_tables \
                and b["first_on_page"] and prev["page"] == b["page"] - 1 \
                and len(prev["rows"][0]) == len(b["rows"][0]):
            rows = b["rows"]
            if b["header"] and prev["header"] and rows[0] == prev["rows"][0]:
                res.omitted.append(" ".join(rows[0]))      # repeated header row
                rows = rows[1:]
            prev["rows"].extend(rows)
            continue
        # consecutive two-column rows -> one table
        if b["kind"] == "cols" and prev and prev["kind"] == "cols_table" and not moved \
                and len(prev["rows"][0]) == len(b["cells"]):
            prev["rows"].append(b["cells"])
            continue
        if b["kind"] == "cols":
            out.append(dict(kind="cols_table", rows=[b["cells"]], page=b["page"], y=b["y"]))
            continue
        # paragraph split by a page/column break, wrapped reference, split italic caption
        if b["kind"] == "para" and prev and prev["kind"] == "para" and "\n" not in prev["text"]:
            a, c = prev["text"], b["text"]
            merged = None
            if re.search(r"[A-Za-z0-9,;:\-–(]$", a) and re.match(r"[a-z(]", c):
                merged = a + " " + c
            elif re.search(r"(?<!\*)\*$", a) and re.match(r"\*(?!\*)", c) and not re.search(r"[.!?:]\*$", a) \
                    and prev["page"] == b["page"]:
                merged = a[:-1] + " " + c[1:]
            elif prev.get("end_full") and _CJK_START.match(c) and not _ITEM_RE.match(c) \
                    and re.search(f"[{_CJK},·、)\\]」』]$", a):
                # CJK text continued in the next block or on the next page
                sep = "" if (D.wrap_kept and not prev.get("end_space") and _CJK_END.search(a)) else " "
                merged = a + sep + c
            elif prev["page"] == b["page"] and re.match(r"(\[\d+\]|\d+\.)\s", a) \
                    and not re.match(r"\[\d|\d+\.\s|[-#>|]", c) \
                    and 4 < b["x"] - prev["x"] < 40 and b["y"] - prev.get("y1", b["y"]) < D.body_size * 0.5:
                merged = a + " " + c          # hanging-indent continuation (references, numbered items)
            if merged is not None:
                prev["text"] = merged
                prev.update(y1=b.get("y1", prev.get("y1")), end_full=b.get("end_full"),
                            end_space=b.get("end_space"))
                continue
        out.append(b)
    # cover page: a sparse page 1 holding a title size used nowhere else
    for b in out:
        b["cover"] = D.has_cover and b.get("page") == 1
    return out


def _render(blocks, D: _Doc, opts: Options, res: Result) -> str:
    parts: list[str] = []
    in_center = False

    def center(on):
        nonlocal in_center
        if on != in_center:
            parts.append("<div align=\"center\">" if on else "</div>")
            in_center = on

    i = 0
    while i < len(blocks):
        b = blocks[i]
        k = b["kind"]
        cover = b.get("cover") and k != "marker"
        if cover and k not in ("table", "cols_table", "image"):
            center(True)
        elif k != "marker":
            if in_center:
                center(False)
                if not b.get("cover"):
                    parts.append("---")
        if k == "marker":
            nxt = next((x for x in blocks[i + 1:] if x["kind"] != "marker"), None)
            if in_center and not (nxt and nxt.get("cover")):
                center(False)
                parts.append("---")
            parts.append(b["text"])
        elif k == "heading":
            text = b["text"]
            if b["level"] == 0:
                parts.append(f"**{text}**")
            else:
                # consecutive headings of the same level on the cover form one title
                while b.get("cover") and i + 1 < len(blocks) and blocks[i + 1]["kind"] == "heading" \
                        and blocks[i + 1]["level"] == b["level"]:
                    i += 1
                    text += "<br>" + blocks[i]["text"]
                line = "#" * b["level"] + " " + text
                if b.get("callout"):
                    line = "> " + line
                parts.append(line)
                if b.get("cover") and b["level"] == 1:
                    parts.append("---")
        elif k == "para":
            parts.append(b["text"])
        elif k == "callout":
            body = "> " + b["text"].replace("\n", "\n> ")
            if parts and parts[-1].startswith("> ") and i > 0 and blocks[i - 1]["kind"] == "callout":
                title_only = re.fullmatch(r"> \*\*[^*\n]+\*\*", parts[-1]) is not None
                parts[-1] += ("\n" if title_only else "\n>\n") + body
            else:
                parts.append(body)
        elif k == "code":
            if parts and parts[-1].startswith("```") and blocks[i - 1]["kind"] == "code":
                parts[-1] = parts[-1][:-4] + "\n\n" + b["text"] + "\n```"
            else:
                parts.append("```\n" + b["text"] + "\n```")
        elif k == "table":
            parts.append(_table_md(b["rows"], b["header"]))
        elif k == "cols_table":
            parts.append(_table_md(b["rows"], False))
        elif k == "image":
            caption = ""
            for nb in blocks[i + 1:i + 3]:
                if nb["kind"] == "para" and re.match(r"\**(Figure|Fig\.|Table|Chart)\s*\d", nb["text"]):
                    caption = re.sub(r"\s+", " ", nb["text"].strip("*")).strip()
                    break
            alt = (caption[:150] + ("…" if len(caption) > 150 else "")) if caption else f"Figure {b['n']}"
            alt = alt.replace("[", "(").replace("]", ")")
            name = f"figure_{b['n']}_p{b['page']:02d}.{b['ext']}"
            if opts.embed_images:
                mime = "jpeg" if b["ext"] in ("jpg", "jpeg") else b["ext"]
                src = f"data:image/{mime};base64," + base64.b64encode(b["data"]).decode()
            else:
                src = f"{opts.asset_dir}/{name}"
                res.assets[src] = b["data"]
            parts.append(f"![{alt}]({src})")
        i += 1
    if in_center:
        parts.append("</div>")
    text = "\n\n".join(parts)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


# --------------------------------------------------------------------------- verification

def _tokens(text: str) -> collections.Counter:
    return collections.Counter(t.lower() for t in re.findall(r"[^\W_]+", text))


def verify(pdf_bytes: bytes, markdown: str, D: _Doc | None = None, omitted=()) -> dict:
    """Compare the words of the PDF body text with the words of the Markdown.

    ``omitted`` is text the converter dropped on purpose (repeated table headers);
    it is counted separately instead of being reported as missing."""
    if D is None:
        D = _Doc(pymupdf.open(stream=pdf_bytes, filetype="pdf"), Options())
    # Join the PDF's lines the way the converter joins wrapped lines, so that a CJK word split
    # across a line break counts as one word on both sides (and a wrongly split one is caught).
    text, prev, prev_pno = "", None, None
    for pno, (page, d) in enumerate(zip(D.doc, D.pages)):
        for b in d["blocks"]:
            if b["type"]:
                continue
            for l in b["lines"]:
                t = _line_text(l)
                if not t.strip() or D.is_running(page, l):
                    continue
                if prev is not None:
                    text += _wrap_sep(_line_text(prev), t, D.wrap_kept and D._is_full(prev_pno, prev))
                text += t
                prev, prev_pno = l, pno
    # "*" is dropped on both sides: bold/italic markers may sit inside a word ("**ab**c").
    a = _tokens(text.replace("*", ""))
    md = re.sub(r"<!--.*?-->", " ", markdown)
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", md)
    md = re.sub(r"</?[A-Za-z][^>\n]*>", " ", md)        # only real HTML tags, not "<text in brackets>"
    b = _tokens(md.replace("*", ""))
    om = _tokens(" ".join(omitted))
    missing, extra = a - (b + om), b - a
    return {
        "omitted_words": sum(om.values()),
        "pdf_words": sum(a.values()),
        "md_words": sum(b.values()),
        "missing": dict(missing.most_common(50)),
        "extra": dict(extra.most_common(50)),
        "text_complete": not missing,
    }


def convert_file(path: str, options: Options | None = None) -> Result:
    with open(path, "rb") as f:
        return convert(f.read(), options)
