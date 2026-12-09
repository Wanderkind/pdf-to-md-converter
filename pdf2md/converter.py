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
import inspect
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field

import pymupdf

__all__ = ["Options", "Result", "convert", "convert_file"]

# PyMuPDF 2.x enables its optional ONNX layout model inside find_tables() by default,
# which is slow and changes results depending on whether pymupdf_layout is installed.
_FIND_TABLES_KW = (
    {"use_layout": False}
    if hasattr(pymupdf, "table")
    and "use_layout" in inspect.signature(pymupdf.table.find_tables).parameters
    else {}
)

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
    "|\\[\\d+\\]\\s"                                           # [1]  [2]  reference markers
    "|\\(?[가나다라마바사아자차카타파하][.)]\\s"  # 가. 나. … 하.
    f"|[{BULLETS}※]"                                      # bullets, reference mark
    "|[-–]\\s)")
_KO_ITEM_RE = re.compile(r"^\s*\(?[가나다라마바사아자차카타파하][.)]\s")
_REF_ITEM_RE = re.compile(r"^\s*\[\d+\]\s")
_NUM_ITEM_RE = re.compile(r"^(?:\d{1,2}\. |- )")             # Markdown list items
_EQ_TAG_RE = re.compile(r"^\(\d+(?:\.\d+)?[a-z]?\)$")
_NEW_SECTION_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*[.)]?\s|[Ⅰ-Ⅻ]+[.)]\s|부록\s*\d|(?:Section|Chapter|Part|Appendix)\s)",
    re.IGNORECASE,
)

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
    """Translate single-byte and Microsoft PUA (0xF000+byte) codes of Wingdings / Symbol /
    OpenSymbol fonts to the Unicode they depict. Characters that were already extracted as
    proper Unicode are left alone."""
    f = font.lower()
    if re.search(r"wingdings(?![\s_-]*[23])", f):
        table = _WINGDINGS
    elif "symbol" in f.split("+")[-1]:
        table = _SYMBOL
    else:
        return text
    out = []
    for ch in text:
        cp = ord(ch)
        if cp < 0x100:
            out.append(table.get(cp, ch))
        elif 0xF020 <= cp <= 0xF0FF:
            out.append(table.get(cp - 0xF000, ch))
        else:
            out.append(ch)
    return "".join(out)


@dataclass
class Options:
    embed_images: bool = False          # data URIs instead of an asset folder
    remove_images: bool = False         # omit all images from the output
    asset_dir: str = "assets"           # folder name used for extracted images
    page_markers: bool = True           # <!-- Page N --> comments
    merge_split_tables: bool = True     # join a table continued on the next page
    drop_running_text: bool = True      # drop running headers/footers/page numbers

    def __post_init__(self):
        if self.embed_images and self.remove_images:
            raise ValueError("embed_images and remove_images cannot both be True")


@dataclass
class Result:
    markdown: str
    assets: dict = field(default_factory=dict)      # relative path -> bytes
    warnings: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    omitted: list = field(default_factory=list)     # text dropped on purpose (repeated table headers)
    page_starts: dict[int, int] = field(default_factory=dict)  # PDF page -> zero-based Markdown line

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


def _is_mono_font(font: str) -> bool:
    f = font.lower()
    return any(k in f for k in ("mono", "courier", "consolas", "menlo", "d2coding", "fixed"))


def _is_mono(sp) -> bool:
    return bool(sp["flags"] & 8) or _is_mono_font(sp["font"])


def _style(sp) -> str:
    return ("B" if _is_bold(sp) else "") + ("I" if _is_italic(sp) else "")


def _span_gap(prev_sp, sp) -> bool:
    """True when two adjacent spans on one line have a visible horizontal gap (or wrap
    backwards to a stacked sub-expression)."""
    if prev_sp is None:
        return False
    pb, cb = prev_sp.get("bbox"), sp.get("bbox")
    if not pb or not cb:
        return False
    size = min(prev_sp.get("size", 10), sp.get("size", 10))
    return cb[0] - pb[2] > max(1.0, 0.15 * size) or cb[0] < pb[0] - 2.0


def _line_text(line) -> str:
    parts, prev = [], None
    for sp in line["spans"]:
        t = sp["text"]
        if not t:
            continue
        if parts and _span_gap(prev, sp) and not parts[-1][-1].isspace() and not t[0].isspace():
            parts.append(" ")
        parts.append(t)
        prev = sp
    return "".join(parts)


def _nonblank_spans(lines):
    return [sp for l in lines for sp in l["spans"] if sp["text"].strip()]


def _inside(b, r, tol=2.0) -> bool:
    return b[0] >= r[0] - tol and b[1] >= r[1] - tol and b[2] <= r[2] + tol and b[3] <= r[3] + tol


def _center_in(b, r) -> bool:
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return r[0] <= cx <= r[2] and r[1] <= cy <= r[3]


def _norm_running(text: str) -> str:
    text = " ".join(text.split())
    if re.fullmatch(r"(?:page\s+)?\d+(?:\s+(?:of|/)\s+\d+)?|[-–]\s*\d+\s*[-–]",
                    text, re.IGNORECASE):
        return re.sub(r"\d+", "#", text.lower())
    return text


def _norm_numbered(text: str) -> str:
    """Key for margin text containing a number among other words (“Title | Report 7”);
    empty when the line has no digits or nothing but digits."""
    text = " ".join(text.split()).lower()
    if not re.search(r"\d", text) or not re.search(r"[^\W\d_]", text):
        return ""
    return "numbered:" + re.sub(r"\d+", "#", text)


def _in_page_margin(page, line):
    height = page.rect.height
    return line["bbox"][3] < height * 0.08 or line["bbox"][1] > height * 0.92


def _joins_without_space(prev: str) -> bool:
    """A wrapped line ending in a hyphen, dash or slash continues without a space."""
    return (prev.endswith("-") and not prev.endswith(" -") and not prev.endswith("--")) \
        or prev.endswith(("—", "\u00ad")) or (prev.endswith("/") and not prev.endswith(" /"))


def _wrap_sep(prev_text: str, next_text: str, midword_ok: bool, *, mixed=False) -> str:
    """Separator for joining a wrapped line to the next one.

    ``midword_ok`` says the previous line is a full-width wrap in a document that keeps
    trailing spaces at word boundaries: then a missing space between two CJK characters
    means the line was broken inside a word."""
    prev = prev_text.rstrip()
    if _joins_without_space(prev) or prev_text != prev:
        return ""
    following = next_text.lstrip()
    if re.search(r"https?://\S+$", prev) and following \
            and not _ITEM_RE.match(following) and not following.startswith(("-", "[", "(")) \
            and re.match(r"^[A-Za-z0-9%._~:/?#\[\]@!$&'()*+,;=-]+", following):
        return ""
    if midword_ok:
        if _CJK_END.search(prev) and _CJK_START.match(following):
            return ""
        if mixed and prev and following and prev[-1].isalpha() and following[0].isalpha():
            return ""
    return " "


# A printed hyphen at the end of a line, between letters, before a lowercase continuation:
# either part of the word (well-kept) or a typesetter's break (recon-struction).
_LINE_HYPHEN_END = re.compile(r"(?<!-)[^\W\d_]-$")


def _lex(token: str) -> str:
    """Normalise a token for vocabulary lookups: NFC, lowercase, edge punctuation removed."""
    token = re.sub(r"^[^\w]+|[^\w]+$", "", token.replace(" ", " ").strip())
    return unicodedata.normalize("NFC", token).lower()


def _edge_tokens(before: str, after: str) -> tuple[str, str]:
    """The word fragment ending one visual line and the fragment starting the next."""
    left = before.replace(" ", " ").split()
    right = after.replace(" ", " ").split()
    return (_lex(left[-1]) if left else ""), (_lex(right[0]) if right else "")


def _break_context(before: str, after: str, mark: str = "|") -> str:
    tail = before.replace(" ", " ").rstrip()[-18:]
    head = after.replace(" ", " ").lstrip()[:18]
    return f"“…{tail}{mark}{head}…”"


def _hyphen_candidate(before: str, after: str) -> bool:
    after = after.lstrip()
    return bool(_LINE_HYPHEN_END.search(before.rstrip())) and bool(after) and after[0].islower()


def _escape_prose(text: str) -> str:
    text = re.sub(r"([\\*\x60])", r"\\\1", text)
    text = re.sub(r"\[(?=[^]\n]+\]\s*[\[(])", r"\\[", text)
    text = re.sub(r"<(?=[A-Za-z/!?])", r"\\<", text)
    return re.sub(r"&(?=(?:[A-Za-z][A-Za-z0-9]*|#\d+|#[xX][0-9A-Fa-f]+);)", r"\\&", text)


def spans_to_md(lines, markup: bool = True, separator=None) -> str:
    """Join the spans of wrapped lines into one string with bold/italic markup.

    ``separator`` chooses the text at a visual line break."""
    runs: list[list[str]] = []
    for li, line in enumerate(lines):
        if li > 0 and runs:
            prev = runs[-1][0].rstrip()
            hyphen = getattr(separator, "hyphen", None)
            if hyphen and _hyphen_candidate(prev, _line_text(line)) \
                    and hyphen(_line_text(lines[li - 1]), _line_text(line)):
                runs[-1][0] = prev[:-1]                       # typesetter's hyphen: removed
            elif _joins_without_space(prev):
                runs[-1][0] = prev
            elif not runs[-1][0].endswith(" "):
                following = _line_text(line)
                preceding = lines[li - 1]
                runs[-1][0] += (separator(preceding, following) if separator
                                else _wrap_sep(_line_text(preceding), following, False))
        prev_sp = None
        for sp in line["spans"]:
            t, s = sp["text"], _style(sp)
            if not t:
                continue
            if not t.strip() and runs:
                runs[-1][0] += t
                prev_sp = sp
                continue
            if prev_sp is not None and _span_gap(prev_sp, sp) and runs \
                    and not runs[-1][0][-1:].isspace() and not t[0].isspace():
                runs[-1][0] += " "
            if runs and runs[-1][1] == s:
                runs[-1][0] += t
            else:
                runs.append([t, s])
            prev_sp = sp
    out = ""
    for t, s in runs:
        t = _escape_prose(t).replace("\u00ad", "")
        if not markup or not s or not t.strip():
            out += t
            continue
        lead = t[: len(t) - len(t.lstrip())]
        trail = t[len(t.rstrip()):]
        m = {"B": "**", "I": "*", "BI": "***"}[s]
        out += f"{lead}{m}{t.strip()}{m}{trail}"
    return re.sub(r"[ \t]+", " ", out).strip()


def _esc_cell(t: str) -> str:
    return t.replace("|", r"\|")


# --------------------------------------------------------------------------- document analysis

def _luminance(color: int) -> float:
    r, g, b = (color >> 16) & 255, (color >> 8) & 255, color & 255
    return 0.299 * r + 0.587 * g + 0.114 * b


def _opaque_cover_rects(drawings):
    """Opaque axis-aligned filled rectangles as (seqno, rect) for hidden-text detection."""
    out = []
    for d in drawings:
        if d.get("fill") is None:
            continue
        op = d.get("fill_opacity")
        if op is not None and op < 0.99:
            continue
        items = d["items"]
        if items and all(it[0] == "re" for it in items):
            for it in items:
                out.append((d["seqno"], it[1]))
        elif len(items) in (3, 4) and all(it[0] == "l" for it in items):
            if all(abs(it[1].x - it[2].x) <= 0.5 or abs(it[1].y - it[2].y) <= 0.5 for it in items):
                out.append((d["seqno"], d["rect"]))
    return out


def _char_hidden(cb, rects, seqno, tol_x=0.5, tol_y=1.5) -> bool:
    """True when an opaque rectangle painted later (higher seqno) fully covers the glyph."""
    x0, y0, x1, y1 = cb
    for fseq, r in rects:
        if fseq > seqno and x0 >= r.x0 - tol_x and x1 <= r.x1 + tol_x \
                and y0 >= r.y0 - tol_y and y1 <= r.y1 + tol_y:
            return True
    return False


def _later_covers(drawings):
    """Opaque rectangles that could hide text: those painted after the first item of the page's
    display list that is not a drawing (text or an image). A box painted before any text, such
    as a page background, cannot hide anything and is left out."""
    rects = _opaque_cover_rects(drawings)
    if not rects:
        return []
    seqs = sorted(d["seqno"] for d in drawings)
    first_other = next((i for i, s in enumerate(seqs) if s != i), len(seqs))
    return [(s, r) for s, r in rects if s > first_other]


def _gap_spaced(chars, size, line):
    """Insert a space where two characters of a horizontal line sit apart by a word gap.

    Some writers (presentation exports especially) place every word as its own text run and
    leave the space character out, so the text layer reads "twowords" where the page shows
    "two words". A gap of more than 0.2 em between glyph boxes is a word space: letters inside
    a word touch, and no ordinary document examined spaces its letters by more than 0.15 em."""
    d = line.get("dir", (1, 0))
    if len(chars) < 2 or abs(d[0] - 1) > 1e-3 or abs(d[1]) > 1e-3:
        return chars
    limit = max(1.0, 0.2 * (size or 10))
    out = [chars[0]]
    for prev, c in zip(chars, chars[1:]):
        gap = c["bbox"][0] - prev["bbox"][2]
        if gap > limit and not prev["c"].isspace() and not c["c"].isspace():
            x0, y0, _, y1 = prev["bbox"]
            out.append({"c": " ", "origin": (prev["bbox"][2], prev["origin"][1]),
                        "bbox": (prev["bbox"][2], y0, c["bbox"][0], y1), "restored": True})
        out.append(c)
    return out


def _reorder_interleaved_lines(raw):
    """Merge lines within a rawdict block that share the same visual baseline and interleave
    horizontally (common in LibreOffice/Word exports where fallback-font punctuation such as
    em-dashes or curly quotes is placed in a separate line slightly above the CJK baseline).
    Returns True if any line was rebuilt."""
    changed = False
    for b in raw["blocks"]:
        if b["type"] or len(b["lines"]) < 2:
            continue
        lines = b["lines"]
        # Only horizontal lines participate.
        groups: list[list[dict]] = []
        for l in lines:
            d = l.get("dir", (1, 0))
            if abs(d[0] - 1) > 1e-3 or abs(d[1]) > 1e-3:
                groups.append([l])
                continue
            placed = False
            lh = l["bbox"][3] - l["bbox"][1]
            for g in groups:
                gd = g[0].get("dir", (1, 0))
                if abs(gd[0] - 1) > 1e-3 or abs(gd[1]) > 1e-3:
                    continue
                gy0 = min(x["bbox"][1] for x in g)
                gy1 = max(x["bbox"][3] for x in g)
                h_min = min(lh, gy1 - gy0)
                if h_min <= 0:
                    continue
                ov = min(l["bbox"][3], gy1) - max(l["bbox"][1], gy0)
                if ov >= 0.55 * h_min:
                    g.append(l)
                    placed = True
                    break
            if not placed:
                groups.append([l])

        new_lines = []
        block_changed = False
        for g in groups:
            if len(g) == 1:
                new_lines.append(g[0])
                continue
            # Check whether lines in g actually interleave or sit close horizontally (not
            # separate table/layout columns across a wide gap).
            max_sz = max((sp.get("size", 10) for l in g for sp in l["spans"]), default=10.0)
            by_x = sorted(g, key=lambda l: l["bbox"][0])
            close_horz = True
            cur_x1 = by_x[0]["bbox"][2]
            overlaps_x = False
            for l in by_x[1:]:
                if l["bbox"][0] < cur_x1 - 0.5:
                    overlaps_x = True
                if l["bbox"][0] > cur_x1 + max(24.0, 2.2 * max_sz):
                    close_horz = False
                    break
                cur_x1 = max(cur_x1, l["bbox"][2])
            out_of_order = [id(l) for l in g] != [id(l) for l in by_x]
            if not (close_horz and (overlaps_x or out_of_order)):
                new_lines.extend(g)
                continue
            # Never merge drop-shadow / faux-bold duplicate lines drawn twice slightly offset.
            line_strs = ["".join(c["c"] for sp in l["spans"] for c in sp.get("chars", ())).strip() for l in g]
            nonempty_strs = [s for s in line_strs if s]
            if len(nonempty_strs) != len(set(nonempty_strs)):
                new_lines.extend(g)
                continue
            line_nonspace = [[(c["c"], c["bbox"][0]) for sp in l["spans"]
                              for c in sp.get("chars", ()) if not c["c"].isspace()] for l in g]
            is_shadow = False
            for idx_a, ca in enumerate(line_nonspace):
                if len(ca) < 2:
                    continue
                for cb in line_nonspace[idx_a + 1:]:
                    if len(cb) < 2:
                        continue
                    matches = sum(1 for ch, x in ca if any(ch2 == ch and abs(x2 - x) <= 3.0 for ch2, x2 in cb))
                    if matches >= 0.5 * min(len(ca), len(cb)):
                        is_shadow = True
                        break
                if is_shadow:
                    break
            if is_shadow:
                new_lines.extend(g)
                continue

            # Collect all characters with their span metadata, sorted left-to-right by x0.
            char_items = []
            for l in g:
                for sp in l["spans"]:
                    meta = {k: v for k, v in sp.items() if k != "chars"}
                    for c in sp.get("chars", ()):
                        char_items.append((c, meta))
            if not char_items:
                new_lines.extend(g)
                continue
            # Drop space characters whose x-center lies inside a non-space character (fallback
            # runs often duplicate spaces where a dash/quote sits).
            nonspace_xs = [(c["bbox"][0], c["bbox"][2]) for c, _ in char_items if not c["c"].isspace()]
            kept = []
            for c, meta in char_items:
                if c["c"].isspace():
                    cx = (c["bbox"][0] + c["bbox"][2]) / 2
                    if any(x0 - 0.5 <= cx <= x1 + 0.5 for x0, x1 in nonspace_xs):
                        continue
                kept.append((c, meta))
            kept.sort(key=lambda item: (item[0]["bbox"][0], item[0]["bbox"][1]))
            # Deduplicate overlapping spaces at nearly the same x.
            dedup = []
            for c, meta in kept:
                if c["c"].isspace() and dedup and dedup[-1][0]["c"].isspace() \
                        and c["bbox"][0] <= dedup[-1][0]["bbox"][2] + 1.0:
                    continue
                dedup.append((c, meta))
            # Group adjacent characters sharing span style into spans.
            rebuilt_spans = []
            for c, meta in dedup:
                key = (meta.get("font"), round(meta.get("size", 10), 2),
                       meta.get("flags"), meta.get("color"))
                if rebuilt_spans and rebuilt_spans[-1][0] == key:
                    rebuilt_spans[-1][2].append(c)
                else:
                    rebuilt_spans.append((key, meta, [c]))
            spans_out = []
            for _, meta, cs in rebuilt_spans:
                nsp = dict(meta)
                nsp["chars"] = cs
                nsp["bbox"] = (
                    min(c["bbox"][0] for c in cs),
                    min(c["bbox"][1] for c in cs),
                    max(c["bbox"][2] for c in cs),
                    max(c["bbox"][3] for c in cs),
                )
                spans_out.append(nsp)
            merged_line = dict(g[0], spans=spans_out, bbox=(
                min(s["bbox"][0] for s in spans_out),
                min(s["bbox"][1] for s in spans_out),
                max(s["bbox"][2] for s in spans_out),
                max(s["bbox"][3] for s in spans_out),
            ))
            new_lines.append(merged_line)
            block_changed = True
            changed = True
        if block_changed:
            b["lines"] = new_lines
    return changed


def _spaced_dict(raw, force_words=False):
    """Turn a rawdict into the dict PyMuPDF would return, with missing word spaces restored.

    Returns (page_dict, words_or_none, []); words are built only when a space was restored or
    interleaved lines were reordered, so that table code splits the same words the text shows."""
    words = []
    restored = force_words
    for bno, b in enumerate(raw["blocks"]):
        if b["type"]:
            continue
        for lno, l in enumerate(b["lines"]):
            line_chars, prev_sp = [], None
            for sp in l["spans"]:
                chars = _gap_spaced(sp.pop("chars", ()), sp.get("size", 10), l)
                restored = restored or any(c.get("restored") for c in chars)
                sp["text"] = "".join(c["c"] for c in chars)
                if chars and _span_gap(prev_sp, sp):      # spans apart on the line split words too
                    line_chars.append({"c": " "})
                line_chars.extend(chars)
                if chars:
                    prev_sp = sp
            wchars, wno = [], 0
            for c in line_chars + [{"c": " "}]:
                if c["c"].isspace():
                    if wchars:
                        words.append((min(x["bbox"][0] for x in wchars), min(x["bbox"][1] for x in wchars),
                                      max(x["bbox"][2] for x in wchars), max(x["bbox"][3] for x in wchars),
                                      "".join(x["c"] for x in wchars), bno, lno, wno))
                        wno += 1
                        wchars = []
                else:
                    wchars.append(c)
    return raw, (words if restored else None), []


def _extract_visible_page(page, drawings):
    """Extract a page's text dict with the characters that opaque shapes painted later fully cover
    removed. Text in invisible rendering mode is kept: it is normally the searchable text layer
    of a scanned page or of lettering drawn as outlines, so it is the page's real content.

    Returns (page_dict, words_or_none, hidden_lines)."""
    covers = _later_covers(drawings)
    hidden = collections.Counter()
    found = False
    if covers:
        for tr in page.get_texttrace():
            seqno = tr["seqno"]
            tx0, ty0, tx1, ty1 = tr["bbox"]
            # only boxes painted after this text run and overlapping it can hide its characters
            cands = [(f, r) for f, r in covers
                     if f > seqno and r.x0 - 0.5 <= tx1 and tx0 <= r.x1 + 0.5
                     and r.y0 - 1.5 <= ty1 and ty0 <= r.y1 + 1.5]
            if not cands:
                continue
            for u, _gid, orig, cb in tr["chars"]:
                if _char_hidden(cb, cands, seqno):
                    ch = chr(u)
                    hidden[(ch, round(orig[0], 1), round(orig[1], 1))] += 1
                    found = found or bool(ch.strip())
    raw = page.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_IMAGES)
    reordered = _reorder_interleaved_lines(raw)
    if not found:
        return _spaced_dict(raw, force_words=reordered)
    hidden_lines = []
    words = []
    new_blocks = []
    for bno, b in enumerate(raw["blocks"]):
        if b["type"]:
            new_blocks.append(b)
            continue
        new_lines = []
        for lno, l in enumerate(b["lines"]):
            new_spans = []
            vis_chars = []
            hid_parts = []
            prev_hid_cb = None
            for sp in l["spans"]:
                size = sp.get("size", 10)
                run_chars = []

                def flush_run():
                    if not run_chars:
                        return
                    x0 = min(c["bbox"][0] for c in run_chars)
                    y0 = min(c["bbox"][1] for c in run_chars)
                    x1 = max(c["bbox"][2] for c in run_chars)
                    y1 = max(c["bbox"][3] for c in run_chars)
                    nsp = {k: v for k, v in sp.items() if k != "chars"}
                    nsp["text"] = "".join(c["c"] for c in _gap_spaced(run_chars, size, l))
                    nsp["bbox"] = (x0, y0, x1, y1)
                    new_spans.append(nsp)
                    run_chars.clear()

                for c in sp.get("chars", ()):
                    ch = c["c"]
                    key = (ch, round(c["origin"][0], 1), round(c["origin"][1], 1))
                    if hidden[key] > 0:
                        hidden[key] -= 1
                        flush_run()
                        cb = c["bbox"]
                        if prev_hid_cb is not None and cb[0] - prev_hid_cb[2] > max(1.0, 0.15 * size) \
                                and hid_parts and not hid_parts[-1].isspace() and not ch.isspace():
                            hid_parts.append(" ")
                        hid_parts.append(ch)
                        prev_hid_cb = cb
                    else:
                        run_chars.append(c)
                        vis_chars.append((c, size))
                flush_run()

            ht = "".join(hid_parts).strip()
            if ht:
                hidden_lines.append(ht)
            if new_spans:
                nl = dict(l, spans=new_spans, bbox=(
                    min(s["bbox"][0] for s in new_spans),
                    min(s["bbox"][1] for s in new_spans),
                    max(s["bbox"][2] for s in new_spans),
                    max(s["bbox"][3] for s in new_spans),
                ))
                new_lines.append(nl)
                # Build word tuples matching page.get_text("words") from the visible chars
                wchars, wno, prev_cb = [], 0, None
                for c, size in vis_chars:
                    ch = c["c"]
                    cb = c["bbox"]
                    gap = prev_cb is not None and cb[0] - prev_cb[2] > max(1.0, 0.15 * size)
                    if ch.isspace() or gap:
                        if wchars:
                            words.append((
                                min(x["bbox"][0] for x in wchars),
                                min(x["bbox"][1] for x in wchars),
                                max(x["bbox"][2] for x in wchars),
                                max(x["bbox"][3] for x in wchars),
                                "".join(x["c"] for x in wchars),
                                bno, lno, wno,
                            ))
                            wno += 1
                            wchars = []
                        if ch.isspace():
                            prev_cb = cb
                            continue
                    wchars.append(c)
                    prev_cb = cb
                if wchars:
                    words.append((
                        min(x["bbox"][0] for x in wchars),
                        min(x["bbox"][1] for x in wchars),
                        max(x["bbox"][2] for x in wchars),
                        max(x["bbox"][3] for x in wchars),
                        "".join(x["c"] for x in wchars),
                        bno, lno, wno,
                    ))
        if new_lines:
            nb = dict(b, lines=new_lines, bbox=(
                min(l["bbox"][0] for l in new_lines),
                min(l["bbox"][1] for l in new_lines),
                max(l["bbox"][2] for l in new_lines),
                max(l["bbox"][3] for l in new_lines),
            ))
            new_blocks.append(nb)
    raw["blocks"] = new_blocks
    return raw, words, hidden_lines


class _Doc:
    def __init__(self, doc: pymupdf.Document, opts: Options):
        self.doc = doc
        self.opts = opts
        self.drawings = [p.get_drawings() for p in doc]
        self.pages = []
        self.page_words = []
        self.hidden_text = []
        self.hidden_pages = set()
        for pno, (page, dr) in enumerate(zip(doc, self.drawings)):
            d, words, hlines = _extract_visible_page(page, dr)
            self.pages.append(d)
            self.page_words.append(words)
            if hlines:
                self.hidden_text.extend(hlines)
                if _tokens(" ".join(hlines)):
                    self.hidden_pages.add(pno)
        self._normalize()
        self._build_vocabulary()
        self.break_counts = collections.Counter()
        self.break_decisions = {}       # (page, kind, left, right) -> decision, reused by verify()
        self.running = self._find_running() if opts.drop_running_text else set()
        self.column_edges = {}
        self.table_warnings: list[str] = []
        self.page_tables: list[tuple] = []
        self._detect_tables()
        self._measure_pages()
        self._analyze_fonts()

    def _detect_tables(self):
        """Run table geometry detection once per page so both font analysis (excluding table
        interiors from body-size estimation) and page conversion reuse the same regions."""
        for pno, page in enumerate(self.doc):
            drawings = self.drawings[pno]
            try:
                found = page.find_tables(**_FIND_TABLES_KW).tables
            except Exception as e:  # pragma: no cover - defensive
                found = []
                self.table_warnings.append(f"page {pno + 1}: table detection failed ({e})")
            ruled = _ruled_grids(drawings)
            page_words = self.words(pno)
            rules = _horizontal_rules(page, drawings, page_words)
            vruled = _vertical_rule_tables(drawings, page_words, [b for b, _ in ruled])
            claimed = [b for b, _ in ruled] + [b for b, _, _ in vruled]
            # zebra detection is for tables the table finder misses or breaks into fragments;
            # a table it reads whole is left to it
            found_ok = [t.bbox for t in found if not _is_vector_diagram(t, drawings)]
            banded = _shaded_band_tables(page, drawings, page_words, claimed, finder=found_ok)
            claimed = claimed + [b for b, _, _ in banded]
            detected = [t for t in found
                        if not _is_vector_diagram(t, drawings)
                        and not any(_center_in(t.bbox, bounds) or _center_in(bounds, t.bbox)
                                    for bounds in claimed)]
            taken = claimed + [t.bbox for t in detected]
            fallback = _rule_bounded_tables(page, rules, page_words, taken)
            panels, all_boxes = _text_panels(page, drawings, page_words)
            side_by_side = _side_by_side(panels, all_boxes)
            all_bboxes = [b for b in taken + [fb for fb, _ in fallback]
                          if not (side_by_side and _spans_panels(b, side_by_side, all_boxes))]
            self.page_tables.append((ruled, rules, vruled, banded, detected, fallback, all_bboxes,
                                     panels, side_by_side, all_boxes))

    def words(self, pno: int):
        w = self.page_words[pno]
        if w is None:
            w = self.doc[pno].get_text("words")
            self.page_words[pno] = w
        return w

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
        self.wrap_has_spaces = kept > 0 and self.wrap_kept

    def _is_full(self, pno, line) -> bool:
        size = max((sp["size"] for sp in line["spans"]), default=10)
        x, y, right, _ = line["bbox"]
        edge = next((edges[x >= gutter] for top, bottom, gutter, edges
                     in self.column_edges.get(pno, ()) if top <= y < bottom), self.right[pno])
        return right >= edge - 2 * size

    def measure_columns(self, pno, bands, regions):
        edges_by_band = []
        lines = [line["bbox"] for block in self.pages[pno]["blocks"] if not block["type"]
                 for line in block["lines"]
                 if not any(_center_in(line["bbox"], region) for region in regions)]
        for top, bottom, gutter in bands:
            edges = [0.0, 0.0]
            for x, y, right, _ in lines:
                if top <= y < bottom:
                    side = x >= gutter
                    edges[side] = max(edges[side], right)
            if all(edges):
                edges_by_band.append((top, bottom, gutter, edges))
        self.column_edges[pno] = edges_by_band

    # ---- line breaks the layout cannot decide: use the document's own vocabulary
    def _build_vocabulary(self):
        """Words and adjacent word pairs as printed within single lines. A word split by a
        line break never appears here in its joined form, so other occurrences of the same
        word elsewhere in the document are independent evidence for how to rejoin it."""
        self.vocab, self.vocab_pairs = collections.Counter(), collections.Counter()
        for d in self.pages:
            for b in d["blocks"]:
                if b["type"]:
                    continue
                for l in b["lines"]:
                    tokens = [t for t in (_lex(t) for t in _line_text(l).replace(" ", " ").split()) if t]
                    self.vocab.update(tokens)
                    self.vocab_pairs.update(zip(tokens, tokens[1:]))

    def cjk_break(self, pno, before, after, warnings=None, where=""):
        """Separator for a CJK|CJK break the layout cannot decide (no trailing-space evidence,
        or a line that does not reach the edge). Returns "" or " "."""
        left, right = _edge_tokens(before, after)
        key = (pno, "cjk", left, right)
        if warnings is None:                        # verification: reuse the converter's decision
            return self.break_decisions.get(key, " ")
        joined = bool(left and right) and self.vocab[left + right] > 0
        apart = bool(left and right) and self.vocab_pairs[left, right] > 0
        if joined and not apart:
            self.break_counts["joined_by_document_vocabulary"] += 1
            self.break_decisions[key] = ""
            return ""
        self.break_decisions[key] = " "
        if apart and not joined:
            self.break_counts["space_kept_by_document_vocabulary"] += 1
            return " "
        self.break_counts["ambiguous_cjk_break_space_kept"] += 1
        reason = "the word occurs both joined and separated elsewhere" if joined and apart \
            else "no trailing space or other occurrence of the word to decide"
        warnings.append(f"page {pno + 1}: ambiguous{where} line break {_break_context(before, after)} "
                        f"({reason}); kept a space")
        return " "

    def hyphen_break(self, pno, before, after, warnings=None, where=""):
        """True if a printed line-end hyphen is a typesetter's break to remove. Only removed
        when the document itself prints the joined word and never the hyphenated one."""
        left, right = _edge_tokens(before, after)
        key = (pno, "hyphen", left, right)
        if warnings is None:
            return self.break_decisions.get(key, False)
        joined = bool(left and right) and self.vocab[left + right] > 0
        hyphenated = bool(left and right) and self.vocab[f"{left}-{right}"] > 0
        self.break_decisions[key] = joined and not hyphenated
        if joined and not hyphenated:
            self.break_counts["hyphen_removed_by_document_vocabulary"] += 1
            return True
        if hyphenated and not joined:
            self.break_counts["hyphen_kept_by_document_vocabulary"] += 1
            return False
        self.break_counts["ambiguous_hyphen_kept"] += 1
        warnings.append(f"page {pno + 1}: ambiguous{where} hyphen at a line break "
                        f"{_break_context(before, after)} (could be part of the word or a "
                        f"typesetting break); kept the printed hyphen")
        return False

    def wrap_separator(self, pno, warnings):
        def separator(line, following):
            text = _line_text(line)
            full = self._is_full(pno, line)
            if full and not self.wrap_kept and _CJK_END.search(text) and _CJK_START.match(following):
                return self.cjk_break(pno, text, following, warnings)
            mixed = self.wrap_has_spaces and bool(re.search(f"[{_CJK}]", text + following))
            return _wrap_sep(text, following, self.wrap_kept and full, mixed=mixed)
        separator.hyphen = lambda before, after: self.hyphen_break(pno, before, after, warnings)
        return separator

    def _find_running(self) -> set:
        n = len(self.doc)
        if n < 2:
            return set()
        counts, numbered = collections.Counter(), collections.Counter()
        for page, d in zip(self.doc, self.pages):
            seen, seen_numbered = set(), set()
            for b in d["blocks"]:
                if b["type"]:
                    continue
                for l in b["lines"]:
                    t = _line_text(l)
                    if t.strip() and _in_page_margin(page, l):
                        seen.add(_norm_running(t))
                        seen_numbered.add(_norm_numbered(t))
            counts.update(seen)
            numbered.update(seen_numbered)
        running = {k for k, v in counts.items() if v >= max(2, 0.5 * n)}
        # Text that carries a changing number ("Report title 7") needs at least three pages of
        # evidence: on a two-page document a numbered label ("Sample 31") is as likely as a
        # running footer.
        running |= {k for k, v in numbered.items() if k and v >= max(3, 0.5 * n)}
        return running

    def is_running(self, page, line) -> bool:
        if not self.running:
            return False
        if not _in_page_margin(page, line):
            return False
        text = _line_text(line)
        return _norm_running(text) in self.running or _norm_numbered(text) in self.running

    def _analyze_fonts(self):
        chars_body = collections.Counter()
        sig_body = collections.Counter()
        chars_all = collections.Counter()
        sig_all = collections.Counter()
        heads = collections.defaultdict(set)
        for pno, (page, d) in enumerate(zip(self.doc, self.pages)):
            t_bboxes = self.page_tables[pno][6] if pno < len(self.page_tables) else ()
            for b in d["blocks"]:
                if b["type"]:
                    continue
                for l in b["lines"]:
                    sps = [sp for sp in l["spans"] if sp["text"].strip()]
                    if not sps or self.is_running(page, l):
                        continue
                    in_table = any(_center_in(l["bbox"], r) for r in t_bboxes)
                    for sp in sps:
                        n = len(sp["text"].strip())
                        sz = round(sp["size"] * 2) / 2
                        sg = (sp["font"], sp["color"])
                        chars_all[sz] += n
                        sig_all[sg] += n
                        if not in_table:
                            chars_body[sz] += n
                            sig_body[sg] += n
        # Prefer non-table prose for body font size so dense small-font appendix tables do not
        # shrink body_size and turn normal prose into headings.
        use_body = sum(chars_body.values()) >= 50
        chars = chars_body if use_body else chars_all
        sig = sig_body if use_body else sig_all
        self.body_size = chars.most_common(1)[0][0] if chars else 10.0
        self.body_sig = sig.most_common(1)[0][0] if sig else ("", 0)
        # A standalone large line at the very bottom of the last page with nothing after it
        # (e.g. an issuer / signature line on an official notice) is not a section heading.
        self.signoffs: set[int] = set()
        if self.pages:
            last_pno = len(self.pages) - 1
            last_page, last_d = self.doc[last_pno], self.pages[last_pno]
            last_lines = [l for b in last_d["blocks"] if not b["type"] for l in b["lines"]
                          if _line_text(l).strip() and not self.is_running(last_page, l)]
            last_lines.sort(key=lambda l: (l["bbox"][1], l["bbox"][0]))
            has_img_after = lambda y: any(b["type"] == 1 and b["bbox"][1] >= y for b in last_d["blocks"])
            if len(last_lines) >= 2:
                tail, before_tail = last_lines[-1], last_lines[-2]
                if self._heading_size([tail]) is not None \
                        and tail["bbox"][1] > last_page.rect.height * 0.65 \
                        and tail["bbox"][1] - before_tail["bbox"][3] > 2 * self.body_size \
                        and not has_img_after(tail["bbox"][1]):
                    self.signoffs.add(id(tail))
        for pno, (page, d) in enumerate(zip(self.doc, self.pages)):
            t_bboxes = self.page_tables[pno][6] if pno < len(self.page_tables) else ()
            for b in d["blocks"]:
                if b["type"]:
                    continue
                prose_block = self._is_nonbold_prose_block(b["lines"])
                for l in b["lines"]:
                    if id(l) in self.signoffs or any(_center_in(l["bbox"], r) for r in t_bboxes):
                        continue
                    if prose_block and not all(_is_bold(s) for s in _nonblank_spans([l])):
                        continue
                    size = self._heading_size([l])
                    if size is not None:
                        heads[size].add(pno)
        # sizes within 10% of each other form one level, except cover-only sizes on page 1
        multi = len(self.doc) > 1
        clusters: list[list[float]] = []
        for s in sorted(heads, reverse=True):
            prev = clusters[-1] if clusters else None
            if prev and prev[-1] / s <= 1.1 and not (multi and (heads[s] == {0} or heads[prev[-1]] == {0})):
                prev.append(s)
            else:
                clusters.append([s])
        pages_of = [set().union(*(heads[s] for s in c)) for c in clusters]
        self.levels: dict[float, int] = {}
        title = 0 if multi and clusters and pages_of[0] == {0} else None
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

    def _is_nonbold_prose_block(self, lines) -> bool:
        """True when a multi-line non-bold block reads like wrapped prose rather than a heading."""
        nonblank = [l for l in lines if _line_text(l).strip()]
        if len(nonblank) < 2:
            return False
        sps = _nonblank_spans(nonblank)
        if not sps or all(_is_bold(s) for s in sps):
            return False
        max_size = max(s["size"] for s in sps)
        if max_size >= self.body_size * 1.5:
            return False
        texts = [_line_text(l).strip() for l in nonblank]
        return any(re.search(r"[.,;:]$", t) for t in texts) or sum(len(t) for t in texts) > 60

    def _heading_size(self, lines):
        """Rounded font size if the line(s) look like a heading, else None.
        Bold text larger than the body counts; so does short, clearly larger, upright text
        (some fonts have no bold weight)."""
        sps = _nonblank_spans(lines)
        if not sps:
            return None
        rsize = round(max(s["size"] for s in sps) * 2) / 2
        if rsize <= self.body_size * 1.08:
            return None
        if not all(_is_bold(s) for s in sps):
            text = "".join(_line_text(l) for l in lines).strip()
            if any(_is_italic(s) for s in sps) or rsize < self.body_size * 1.2 \
                    or len(text) > 60 or re.search(r"[.,;:]$", text):
                return None
        return rsize

    def heading_level(self, line_or_lines):
        lines = line_or_lines if isinstance(line_or_lines, list) else [line_or_lines]
        if any(id(l) in self.signoffs for l in lines):
            return 0
        size = self._heading_size(lines)
        return None if size is None else self.levels.get(size)


# --------------------------------------------------------------------------- tables

def _stroked_h_lines(drawings, min_len=20.0):
    """Visible stroked horizontal segments as (x0, x1, y, width)."""
    segs = []
    for d in drawings:
        if d["type"] == "f":
            continue
        col = d.get("color")
        if col is not None and min(col) >= 0.985:
            continue
        w = d.get("width") or 0.0
        for it in d["items"]:
            if it[0] == "l":
                a, b = it[1], it[2]
                if abs(a.y - b.y) < 0.8 and abs(a.x - b.x) >= min_len:
                    segs.append((min(a.x, b.x), max(a.x, b.x), (a.y + b.y) / 2, w))
    return segs


def _grid_segments(drawings):
    """Extract visible horizontal and vertical table-rule segments from both stroked lines and
    filled hairline rectangles (width or height <= 2.5pt). Collinear touching hairline-rectangle
    pieces (per-cell borders) are joined into continuous horizontal runs; stroked lines are kept
    as drawn. Returns (merged_h, raw_h, raw_v)."""
    raw_h = []                                     # thin rectangles (pieces to be joined)
    line_h = []                                    # stroked lines, used as drawn
    raw_v = []
    for drawing in drawings:
        dtype = drawing.get("type") or ""
        if dtype == "f":
            fill = drawing.get("fill")
            if fill is None or min(fill) >= 0.985:
                continue
            op = drawing.get("fill_opacity")
            if op is not None and op < 0.1:
                continue
            items = drawing["items"]
            rects = []
            if items and all(it[0] == "re" for it in items):
                rects = [it[1] for it in items]
            elif len(items) in (3, 4) and all(it[0] == "l" for it in items):
                if all(abs(it[1].x - it[2].x) <= 0.5 or abs(it[1].y - it[2].y) <= 0.5 for it in items):
                    rects = [drawing["rect"]]
            for r in rects:
                if r.height <= 2.5 and r.width >= 15:
                    raw_h.append((r.x0, r.x1, (r.y0 + r.y1) / 2))
                elif r.width <= 2.5 and r.height >= 6:
                    raw_v.append(((r.x0 + r.x1) / 2, r.y0, r.y1))
            continue
        col = drawing.get("color")
        visible_stroke = col is None or min(col) < 0.985
        fill = drawing.get("fill")
        visible_fill = fill is not None and min(fill) < 0.985
        for item in drawing["items"]:
            if item[0] == "l" and visible_stroke:
                first, last = item[1:]
                x0, x1 = sorted((first.x, last.x))
                y0, y1 = sorted((first.y, last.y))
                if abs(y1 - y0) <= 0.5 and x1 - x0 >= 30:
                    line_h.append((x0, x1, (y0 + y1) / 2))
                elif abs(x1 - x0) <= 0.5 and y1 - y0 >= 6:
                    raw_v.append(((x0 + x1) / 2, y0, y1))
            elif item[0] == "re" and (visible_stroke or visible_fill):
                r = item[1]
                if r.height <= 2.5 and r.width >= 15:
                    raw_h.append((r.x0, r.x1, (r.y0 + r.y1) / 2))
                elif r.width <= 2.5 and r.height >= 6:
                    raw_v.append(((r.x0 + r.x1) / 2, r.y0, r.y1))
    # Merge collinear touching horizontal segments (e.g. per-cell hairline borders).
    by_y: list[list] = []                          # [y, [(x0, x1, y), ...]]
    for x0, x1, y in sorted(raw_h, key=lambda s: (s[2], s[0])):
        if by_y and abs(y - by_y[-1][0]) <= 1.2:
            by_y[-1][1].append((x0, x1, y))
        else:
            by_y.append([y, [(x0, x1, y)]])
    # Stroked lines are used as drawn: joining per-cell line pieces would turn the partial rules
    # around merged cells into full-width ones and split such tables into overlapping grids.
    merged_h = list(line_h)
    for _, segs in by_y:
        segs.sort(key=lambda s: s[0])
        cx0, cx1, ys = segs[0][0], segs[0][1], [segs[0][2]]
        for x0, x1, y in segs[1:]:
            if x0 <= cx1 + 2.0:
                cx1 = max(cx1, x1)
                ys.append(y)
            else:
                if cx1 - cx0 >= 30:
                    merged_h.append((cx0, cx1, sum(ys) / len(ys)))
                cx0, cx1, ys = x0, x1, [y]
        if cx1 - cx0 >= 30:
            merged_h.append((cx0, cx1, sum(ys) / len(ys)))
    return merged_h, raw_h + line_h, raw_v


def _ruled_grids(drawings):
    """Use drawn boundaries when they explicitly describe a complete ruled grid."""
    merged_h, _, raw_v = _grid_segments(drawings)
    if not merged_h or not raw_v:
        return []

    # Cluster horizontal spans with matching (left, right) within 1.5pt (stroke overhang)
    h_groups: list[list] = []                      # [left, right, [ys]]
    for x0, x1, y in merged_h:
        for g in h_groups:
            if abs(g[0] - x0) <= 1.5 and abs(g[1] - x1) <= 1.5:
                g[2].append(y)
                break
        else:
            h_groups.append([x0, x1, [y]])

    # Cluster vertical segments by x within 1.5pt and merge collinear touching vertical segments
    v_by_x = collections.defaultdict(list)
    for x, y0, y1 in raw_v:
        placed = False
        for kx in list(v_by_x):
            if abs(kx - x) <= 1.5:
                v_by_x[kx].append((x, y0, y1))
                placed = True
                break
        if not placed:
            v_by_x[x].append((x, y0, y1))
    vertical = []
    for segs in v_by_x.values():
        vx = sum(s[0] for s in segs) / len(segs)
        segs.sort(key=lambda s: s[1])
        vruns = []
        cy0, cy1 = segs[0][1], segs[0][2]
        for _, y0, y1 in segs[1:]:
            if y0 <= cy1 + 2.0:
                cy1 = max(cy1, y1)
            else:
                vruns.append((cy0, cy1))
                cy0, cy1 = y0, y1
        vruns.append((cy0, cy1))
        vertical.append((vx, vruns))

    grids = []

    def save_grid(left, right, rows):
        # Leave merged or irregular cells (including partial row-dividing rules for rowspans)
        # to _vertical_rule_tables / the general detector.
        if len(rows) >= 2 and len({tuple(round(cell[0], 1) for cell in row) for row in rows}) == 1:
            top, bottom = rows[0][0][1], rows[-1][0][3]
            if any(top + 2 < hy < bottom - 2 and hx0 >= left - 2 and hx1 <= right + 2
                   and (hx1 - hx0) < (right - left) - 4 for hx0, hx1, hy in merged_h):
                return
            grids.append(((left, top, right, bottom), rows))

    def open_edges(left, right, stops):
        """A first or last row closed only by the vertical rules (no top or bottom border):
        when every column rule runs past the outermost horizontal rule to the same point, that
        point is the table's edge."""
        cols = [segs for x, segs in vertical if left - 1.5 <= x <= right + 1.5]
        if len(cols) < 3 or not any(abs(x - left) <= 1.5 for x, _ in vertical) \
                or not any(abs(x - right) <= 1.5 for x, _ in vertical):
            return stops
        tops, bottoms = [], []
        for segs in cols:
            span = [(s, e) for s, e in segs if s <= stops[0] + 1.5 and e >= stops[-1] - 1.5]
            if not span:
                return stops
            tops.append(min(s for s, _ in span))
            bottoms.append(max(e for _, e in span))
        out = list(stops)
        if max(tops) - min(tops) <= 1.5 and stops[0] - max(tops) >= 6:
            out.insert(0, sum(tops) / len(tops))
        if max(bottoms) - min(bottoms) <= 1.5 and min(bottoms) - stops[-1] >= 6:
            out.append(sum(bottoms) / len(bottoms))
        return out

    for left, right, ys in h_groups:
        rows = []
        stops = _merge_ys(ys, tol=1.2)
        if len(stops) >= 2:
            stops = open_edges(left, right, stops)
        for top, bottom in zip(stops, stops[1:]):
            columns = sorted(x for x, segments in vertical if left - 1.5 <= x <= right + 1.5
                             and any(start <= top + 1.5 and end >= bottom - 1.5 for start, end in segments))
            if len(columns) < 3 or abs(columns[0] - left) > 1.5 or abs(columns[-1] - right) > 1.5:
                save_grid(left, right, rows)
                rows = []
                continue
            rows.append([(x0, top, x1, bottom) for x0, x1 in zip(columns, columns[1:])])
        save_grid(left, right, rows)

    # Complete grids never overlap. Overlapping candidates come from merged cells (a rule that
    # skips a column which spans several rows); leave such tables to the other detectors
    # rather than letting partial grids claim the same cells twice.
    def overlap(a, b):
        return min(a[2], b[2]) - max(a[0], b[0]) > 2 and min(a[3], b[3]) - max(a[1], b[1]) > 2
    return [g for g in grids if not any(o is not g and overlap(g[0], o[0]) for o in grids)]


def _is_vector_diagram(table, drawings) -> bool:
    """True when a generic find_tables() hit sits on top of a vector illustration (circles,
    arcs, diagonal arrows) rather than a real table."""
    tb = pymupdf.Rect(table.bbox)
    diags = 0
    curves = 0
    for d in drawings:
        r = d["rect"]
        if not r.intersects(tb):
            continue
        n_c = 0
        n_axis_l = 0
        for it in d["items"]:
            if it[0] == "l":
                a, b = it[1], it[2]
                dx, dy = abs(a.x - b.x), abs(a.y - b.y)
                if dx > 2.0 and dy > 2.0 and (dx * dx + dy * dy) >= 64.0:
                    diags += 1
                elif dx <= 1.0 or dy <= 1.0:
                    n_axis_l += 1
            elif it[0] == "c":
                n_c += 1
        # A circle / arc / plot curve has curves without a 4-sided rounded-rect box.
        if n_c > 0 and max(r.width, r.height) >= 12.0 and not (n_axis_l == 4 and n_c == 4):
            curves += 1
    if diags < 2 and curves < 2:
        return False
    has_missing = any(c is None for r in table.rows for c in r.cells)
    return len(table.rows) <= 3 or has_missing or (diags + curves) >= 6


def _text_lines_in(box, words) -> int:
    """Number of distinct text lines (baselines) whose words sit inside ``box``."""
    mids = sorted((w[1] + w[3]) / 2 for w in words
                  if box.x0 <= (w[0] + w[2]) / 2 <= box.x1 and box.y0 <= (w[1] + w[3]) / 2 <= box.y1)
    return sum(1 for i, m in enumerate(mids) if i == 0 or m - mids[i - 1] > 3)


def _horizontal_rules(page, drawings, words=None):
    """Horizontal rules as (x0, x1, y): drawn lines, hairline rectangles, and the top and
    bottom edges of non-white filled bands (shaded table rows)."""
    segs = []
    for d in drawings:
        fill = d.get("fill")
        shaded = fill is not None and min(fill) < 0.985
        if d["type"] == "f":
            if shaded:
                r = d["rect"]
                if r.width >= 40 and r.height <= 0.8 * page.rect.height:
                    if r.height <= 2.5:
                        segs.append((r.x0, r.x1, (r.y0 + r.y1) / 2))
                    else:
                        segs += [(r.x0, r.x1, r.y0), (r.x0, r.x1, r.y1)]
            continue
        col = d.get("color")
        visible_stroke = col is None or min(col) < 0.985
        # Skip straight edges belonging to a closed non-shaded rounded-corner card box so
        # stacked outlined cards are not mistaken for horizontal table rules. A rounded box
        # holding a single line of text (a label and its value) is a table row and keeps them.
        r_box = d["rect"]
        rounded_card = not shaded and r_box.height > 2.5 and any(it[0] == "c" for it in d["items"])             and (words is None or _text_lines_in(r_box, words) >= 2)
        for it in d["items"]:
            if it[0] == "l" and visible_stroke and not rounded_card:
                a, b = it[1], it[2]
                if abs(a.y - b.y) < 0.8 and abs(a.x - b.x) >= 40:
                    segs.append((min(a.x, b.x), max(a.x, b.x), (a.y + b.y) / 2))
            elif it[0] == "re":
                r = it[1]
                if r.width < 40 or r.height > 0.8 * page.rect.height:
                    continue
                if r.height <= 2.5 and (visible_stroke or shaded):
                    segs.append((r.x0, r.x1, (r.y0 + r.y1) / 2))
                elif shaded:
                    segs += [(r.x0, r.x1, r.y0), (r.x0, r.x1, r.y1)]
    return segs


def _merge_ys(ys, tol=1.5):
    out = []
    for y in sorted(ys):
        if not out or y - out[-1] > tol:
            out.append(y)
    return out


def _separators(rules, x0, x1):
    """y positions of rules or band edges inside x0..x1. Tables often shade or rule each cell
    separately, so any edge at least 40pt wide within the table counts."""
    return _merge_ys(y for a, b, y in rules if min(b, x1) - max(a, x0) >= 40)


def _gap_columns(words, min_gap=10.0):
    """Left edges of text columns: runs of words separated by vertical white space that no
    line crosses. Prose lines run across any such gap, so prose yields a single column."""
    spans = sorted((w[0], w[2]) for w in words)
    cols, right = [], None
    for a, b in spans:
        if right is None or a - right >= min_gap:
            cols.append(a)
            right = b
        else:
            right = max(right, b)
    return cols


def _rule_bounded_tables(page, rules, words, taken):
    """Tables that no detector found: text bounded by at least three full-width horizontal
    rules or band edges (e.g. a "three-line" table: top rule, header rule, bottom rule), laid
    out in columns separated by white space. Returns [(bbox, column left edges)]."""
    groups = []
    for a, b, y in rules:
        if b - a < 120:
            continue
        # rules that belong to a table already found (e.g. one directly above) are not reused
        if any(t[1] - 2 <= y <= t[3] + 2 and min(b, t[2]) - max(a, t[0]) > 0 for t in taken):
            continue
        for g in groups:
            if abs(g[0] - a) <= 6 and abs(g[1] - b) <= 6:
                g[2].append(y)
                break
        else:
            groups.append([a, b, [y]])
    found = []
    for x0, x1, ys in groups:
        ys = _merge_ys(ys)
        run = [ys[0]]
        for y in ys[1:] + [None]:
            if y is not None and y - run[-1] <= 250:
                run.append(y)
                continue
            if len(run) >= 3:
                bbox = (x0, run[0], x1, run[-1])
                if not any(_center_in(bbox, t) or _center_in(t, bbox) for t in taken):
                    inside = [w for w in words if x0 - 2 <= (w[0] + w[2]) / 2 <= x1 + 2
                              and run[0] < (w[1] + w[3]) / 2 < run[-1]]
                    cols = _gap_columns(inside)
                    lines_per_col = [len({round((w[1] + w[3]) / 2) for w in inside
                                          if c - 1 <= w[0] < (cols[i + 1] - 1 if i + 1 < len(cols) else 1e9)})
                                     for i, c in enumerate(cols)]
                    if len(cols) >= 2 and min(lines_per_col) >= 2:
                        found.append((bbox, cols))
            run = [y] if y is not None else []
    return found


def _table_rows(items, y0, y1, seps):
    """Group a table's visual lines (y0, y1, column, words) into rows.

    Banded tables (a rule or shaded band between rows) keep touching lines together. Open
    tables (at most one internal rule, e.g. under the header) have no geometry between rows,
    so a row starts where a line has text in the first column and in another column; a line
    without that (a wrapped cell) continues the row above."""
    internal = [s for s in seps if y0 + 2 < s < y1 - 2]
    if len(internal) >= 2:
        rows, cur, cur_y1 = [], [], None
        for it in items:
            if cur and it[0] > cur_y1 + 3:
                rows.append(cur)
                cur = []
            cur.append(it)
            cur_y1 = it[1] if len(cur) == 1 else max(cur_y1, it[1])
        if cur:
            rows.append(cur)
        return rows
    bands = collections.defaultdict(list)
    for it in items:
        bands[sum(s <= (it[0] + it[1]) / 2 for s in internal)].append(it)
    rows = []
    for band, band_items in sorted(bands.items()):
        baselines = []                                  # items sharing a line across columns
        for it in sorted(band_items, key=lambda it: ((it[0] + it[1]) / 2, it[2])):
            mid = (it[0] + it[1]) / 2
            if baselines and abs(mid - baselines[-1][0]) <= 3:
                baselines[-1][1].append(it)
            else:
                baselines.append([mid, [it]])
        cur = []
        for _, line in baselines:
            cols_here = {it[2] for it in line}
            header_band = internal and band == 0
            anchor = 0 in cols_here and len(cols_here) >= 2 and any(it[2] == 0 for it in cur)
            if cur and anchor and not header_band:
                rows.append(cur)
                cur = []
            cur += line
        if cur:
            rows.append(cur)
    return rows


def _extract_detected_table(page, t, spans, D, warnings, rules=()):
    """Rebuild a table found by the generic detector (shaded or partly ruled tables) from word
    positions: columns from the detector, rows from the text lines themselves. Detector cell
    grids for shaded tables contain sliver cells and spacer rows, so they are not used directly.
    Returns (rows, header, region, columns) or None."""
    best = max(([c for c in r.cells if c and c[2] - c[0] > 15] for r in t.rows), key=len, default=[])
    cols = sorted(c[0] for c in best)
    if len(cols) < 2:
        return None          # a single shaded box is a call-out, not a table
    return _build_text_table(page, t.bbox, cols, spans, D, warnings, rules, adopt_right=True)


def _shaded_band_tables(page, drawings, words, taken, finder=()):
    """Zebra-striped or shaded-band borderless tables: a dark header band plus alternating
    shaded/unshaded row bands (either full-width row fills or touching per-cell fills) with
    multi-column text. Returns [(bbox, cell_rows, cols)]."""
    area = page.rect.width * page.rect.height
    rects = []                                     # (x0, y0, x1, y1, fill_lum)
    for d in drawings:
        fill = d.get("fill")
        if fill is None or min(fill) >= 0.985:
            continue
        op = d.get("fill_opacity")
        if op is not None and op < 0.1:
            continue
        r = d["rect"]
        if r.width < 30 or r.height < 8 or r.height > 0.35 * page.rect.height \
                or r.width * r.height > 0.5 * area:
            continue
        lum = 0.299 * fill[0] + 0.587 * fill[1] + 0.114 * fill[2]
        cand = (r.x0, r.y0, r.x1, r.y1, lum)
        if any(all(abs(a - b) <= 1.5 for a, b in zip(cand[:4], o[:4])) for o in rects):
            continue
        rects.append(cand)
    if not rects:
        return []
    _, _, v_rules = _grid_segments(drawings)

    # Merge horizontally touching filled rects on the same row into full bands.
    rects.sort(key=lambda r: (round(r[1]), r[0]))
    row_groups: list[list[tuple]] = []
    for r in rects:
        placed = False
        for g in row_groups:
            if abs(g[0][1] - r[1]) <= 2.0 and abs(g[0][3] - r[3]) <= 2.0:
                g.append(r)
                placed = True
                break
        if not placed:
            row_groups.append([r])

    bands = []                                     # (x0, y0, x1, y1, lum, cell_xs)
    for g in row_groups:
        g.sort(key=lambda r: r[0])
        cur = [g[0]]
        for r in g[1:]:
            if r[0] <= cur[-1][2] + 2.5 and abs(r[4] - cur[-1][4]) <= 0.15:
                cur.append(r)
            else:
                xs = [cur[0][0]] + [c[2] for c in cur]
                bands.append((xs[0], min(c[1] for c in cur), xs[-1], max(c[3] for c in cur), cur[0][4], xs))
                cur = [r]
        xs = [cur[0][0]] + [c[2] for c in cur]
        bands.append((xs[0], min(c[1] for c in cur), xs[-1], max(c[3] for c in cur), cur[0][4], xs))

    # Group vertically aligned full-table-width bands with matching (x0, x1).
    aligned_groups: list[list] = []                # [x0, x1, [bands]]
    for b in bands:
        if b[2] - b[0] < 150:
            continue
        for ag in aligned_groups:
            if abs(ag[0] - b[0]) <= 4.0 and abs(ag[1] - b[2]) <= 4.0:
                ag[2].append(b)
                break
        else:
            aligned_groups.append([b[0], b[2], [b]])

    found = []
    for gx0, gx1, gbands in aligned_groups:
        gbands.sort(key=lambda b: b[1])
        h_stroked = _stroked_h_lines(drawings, min_len=120.0)
        # Split into contiguous table runs whenever a large vertical gap separates bands,
        # or when a darker header band restarts a new table (e.g. a second table below).
        runs: list[list] = [[gbands[0]]]
        for b in gbands[1:]:
            prev = runs[-1][-1]
            gap = b[1] - prev[3]
            first_lum = runs[-1][0][4]
            new_header = b[4] < 0.5 and len(runs[-1]) >= 2 and abs(b[4] - prev[4]) >= 0.2
            if gap > 100.0 or gap < -2.0 or new_header:
                runs.append([b])
                continue
            # Also split if a gap contains a heading or full-width prose line (e.g. a callout
            # box above or below a table on the same left/right margins).
            if gap > 4.0:
                gap_words = [w for w in words
                             if gx0 - 2 <= (w[0] + w[2]) / 2 <= gx1 + 2
                             and prev[3] < (w[1] + w[3]) / 2 < b[1]]
                if gap_words and b[4] < 0.5 and first_lum > 0.7:
                    # A light callout box above a dark table header: start a fresh run at the header!
                    runs.append([b])
                    continue
                # If the gap or the band below breaks the multi-column layout of the preceding
                # full-width table (e.g. a heading + callout box below a table), stop the run.
                if len(run_so_far := runs[-1]) >= 2 and len(b[5]) <= 2 and len(run_so_far[0][5]) <= 2:
                    cur_words = [w for w in words
                                 if gx0 - 2 <= (w[0] + w[2]) / 2 <= gx1 + 2
                                 and run_so_far[0][1] <= (w[1] + w[3]) / 2 <= prev[3]]
                    cur_cols = _gap_columns(cur_words, min_gap=10.0)
                    if len(cur_cols) >= 2:
                        # Check if a gap line straddles an interior column divider with normal word spacing
                        gap_breaks = False
                        if gap_words:
                            gw_x = sorted(gap_words, key=lambda w: w[0])
                            col_divs = [c - 2.0 for c in cur_cols[1:]]
                            gap_breaks = any(
                                w[0] < cx - 3 and w[2] > cx + 3 for w in gw_x for cx in col_divs
                            ) or any(
                                abs((w1[1] + w1[3]) / 2 - (w2[1] + w2[3]) / 2) <= 4.0
                                and w1[2] <= cx + 3 and w2[0] >= cx - 3 and w2[0] - w1[2] < 8.0
                                for w1, w2 in zip(gw_x, gw_x[1:]) for cx in col_divs
                            )
                        ext_words = [w for w in words
                                     if gx0 - 2 <= (w[0] + w[2]) / 2 <= gx1 + 2
                                     and run_so_far[0][1] <= (w[1] + w[3]) / 2 <= b[3]]
                        if gap_breaks or len(_gap_columns(ext_words, min_gap=10.0)) < 2:
                            runs.append([b])
                            continue
            runs[-1].append(b)

        for run in runs:
            if len(run) < 2:
                continue
            # Require either a darker header band, or touching multi-cell fills, or >=3 bands.
            has_dark_hdr = run[0][4] < 0.6 and run[1][4] - run[0][4] >= 0.15
            has_cells = len(run[0][5]) >= 3 and all(
                len(b[5]) == len(run[0][5]) and all(abs(a - c) <= 3.0 for a, c in zip(b[5], run[0][5]))
                for b in run
            )
            if not (has_dark_hdr or has_cells or len(run) >= 3):
                continue
            # Build row y-bands (shaded bands + populated alternating white gaps).
            row_ys = []
            for idx, b in enumerate(run):
                if idx > 0:
                    gy0, gy1 = run[idx - 1][3], b[1]
                    if gy1 - gy0 >= 8.0:
                        gw = [w for w in words
                              if gx0 - 2 <= (w[0] + w[2]) / 2 <= gx1 + 2
                              and gy0 < (w[1] + w[3]) / 2 < gy1]
                        if gw:
                            row_ys.append((gy0, gy1))
                row_ys.append((b[1], b[3]))
            if len(row_ys) < 2:
                continue

            # Determine column boundaries: explicit touching cell splits if present, else gaps.
            y_top, y_bot = row_ys[0][0], row_ys[-1][1]
            inside = [w for w in words
                      if gx0 - 2 <= (w[0] + w[2]) / 2 <= gx1 + 2
                      and y_top <= (w[1] + w[3]) / 2 <= y_bot]
            if not inside:
                continue
            if has_cells:
                xs = list(run[0][5])
            else:
                cols = _gap_columns(inside, min_gap=10.0)
                if len(cols) < 2:
                    continue
                xs = [gx0] + [c - 2.0 for c in cols[1:]] + [gx1]

            # Check for one trailing unshaded alternating white row immediately below the last
            # shaded band (common in zebra tables with an even number of body rows).
            # If a stroked horizontal border closes y_bot AND no further closing horizontal rule
            # sits below it for a trailing row, the table ends right at y_bot.
            row_hs = sorted(y1 - y0 for y0, y1 in row_ys)
            med_h = row_hs[len(row_hs) // 2]
            max_tail = max(45.0, 2.2 * med_h)
            matching_h = [hy for hx0, hx1, hy, _ in h_stroked if hx0 <= gx0 + 4 and hx1 >= gx1 - 4]
            has_rule_at_bot = any(abs(hy - y_bot) <= 1.5 for hy in matching_h)
            next_closing_rule = min((hy for hy in matching_h if y_bot + 10.0 <= hy <= y_bot + max_tail),
                                    default=None)
            closed_bottom = has_rule_at_bot and next_closing_rule is None
            has_white_gaps = len(row_ys) > len(run)
            if (has_white_gaps or has_dark_hdr) and not closed_bottom:
                tail_limit = next_closing_rule if next_closing_rule is not None else (y_bot + max_tail)
                below = [w for w in words
                         if gx0 - 2 <= (w[0] + w[2]) / 2 <= gx1 + 2
                         and y_bot < (w[1] + w[3]) / 2 <= tail_limit]
                if below:
                    # Group below words into visual lines top-down; stop at the first gap > 12pt
                    # unless enclosed by an explicit closing rule (multi-line trailing row).
                    blines = []
                    for w in sorted(below, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
                        mid = (w[1] + w[3]) / 2
                        if blines and abs(mid - blines[-1][0]) <= 3.5:
                            blines[-1][1].append(w)
                        else:
                            blines.append([mid, [w]])
                    tail_words = []
                    prev_y1 = y_bot
                    for _, ws in blines:
                        ly0 = min(w[1] for w in ws)
                        ly1 = max(w[3] for w in ws)
                        if next_closing_rule is None and ly0 - prev_y1 > 12.0:
                            break
                        ws_x = sorted(ws, key=lambda w: w[0])
                        crosses = any(w[0] < cx - 3 and w[2] > cx + 3 for w in ws_x for cx in xs[1:-1])
                        straddles = any(
                            a[2] <= cx + 3 and b[0] >= cx - 3 and b[0] - a[2] < 8.0
                            for a, b in zip(ws_x, ws_x[1:]) for cx in xs[1:-1]
                        )
                        if crosses or straddles:
                            tail_words = []
                            break
                        tail_words.extend(ws)
                        prev_y1 = max(prev_y1, ly1)
                    if tail_words:
                        t_cols = {max((i for i, c in enumerate(xs[:-1]) if c - 2 <= (w[0] + w[2]) / 2), default=0)
                                  for w in tail_words}
                        if len(t_cols) >= 2:
                            new_bot = next_closing_rule if next_closing_rule is not None \
                                else (max(w[3] for w in tail_words) + 2.0)
                            row_ys.append((y_bot, new_bot))
                            y_bot = new_bot
                            inside.extend(tail_words)

            bbox = (gx0, y_top, gx1, y_bot)
            if any(_center_in(bbox, t) or _center_in(t, bbox) for t in taken):
                continue
            # PyMuPDF's finder read this table as one table (a single table spanning these columns
            # from this top or above, over most of its height): keep that reading. When it found
            # only fragments (such as just the header row), or nothing, this detector takes over.
            pieces = [t for t in finder if min(bbox[2], t[2]) - max(bbox[0], t[0]) > 4
                      and min(bbox[3], t[3]) - max(bbox[1], t[1]) > 4]
            if len(pieces) == 1 and pieces[0][0] <= bbox[0] + 4 and pieces[0][2] >= bbox[2] - 4                     and pieces[0][1] <= bbox[1] + 4                     and min(pieces[0][3], bbox[3]) - bbox[1] >= 0.6 * (bbox[3] - bbox[1]):
                continue
            # Only borderless tables: shaded rows inside a grid with vertical rules (drawn lines
            # or hairline rectangles) are a ruled table, read by the grid and table finders.
            if any(gx0 + 3 < vx < gx1 - 3 and min(vy1, y_bot) - max(vy0, y_top) >= 6
                   for vx, vy0, vy1 in v_rules):
                continue
            used_cols = {max((i for i, c in enumerate(xs[:-1]) if c - 2 <= (w[0] + w[2]) / 2), default=0)
                         for w in inside}
            if len(used_cols) < 2:
                continue
            cell_rows = [[(xs[i], ry0, xs[i + 1], ry1) for i in range(len(xs) - 1)]
                         for ry0, ry1 in row_ys]
            found.append((bbox, cell_rows, xs[:-1]))
    return found


def _vertical_rule_tables(drawings, words, taken):
    """Tables drawn with aligned vertical rules — including vertical-only parts lists
    (stacked row segments) and open-sided ruled tables (no outer left/right borders,
    possibly with vertically merged rowspan cells).
    Returns [(bbox, cell_rows_or_none, cols)]."""
    # Stroked vertical lines only: hairline rectangles cut into one piece per cell (common in
    # word-processor tables) are full ruled grids, left to _ruled_grids and the table finder;
    # read here as stacked row segments they would split such tables row by row.
    raw_v = []
    for d in drawings:
        if d["type"] == "f":
            continue
        col = d.get("color")
        if col is not None and min(col) >= 0.985:
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            a, b = it[1], it[2]
            if abs(a.x - b.x) <= 1.0 and abs(a.y - b.y) >= 6.0:
                y0, y1 = sorted((a.y, b.y))
                raw_v.append(((a.x + b.x) / 2, y0, y1))
    if not raw_v:
        return []
    h_lines = _stroked_h_lines(drawings)
    # Cluster vertical segments by x (tolerance 3pt) and merge touching segments into runs.
    raw_v.sort(key=lambda s: (s[0], s[1]))
    x_clusters = []
    for x, y0, y1 in raw_v:
        if x_clusters and x - x_clusters[-1][0] <= 3.0:
            x_clusters[-1][1].append((x, y0, y1))
            x_clusters[-1][0] = sum(s[0] for s in x_clusters[-1][1]) / len(x_clusters[-1][1])
        else:
            x_clusters.append([x, [(x, y0, y1)]])
    runs = []                                      # (x, y0, y1, segment_ys)
    for _, segs in x_clusters:
        segs.sort(key=lambda s: s[1])
        cy0, cy1, pts, xs_run = segs[0][1], segs[0][2], [segs[0][1], segs[0][2]], [segs[0][0]]
        for sx, y0, y1 in segs[1:]:
            if y0 <= cy1 + 2.5:
                cy1 = max(cy1, y1)
                pts.extend((y0, y1))
                xs_run.append(sx)
            else:
                if cy1 - cy0 >= 18.0:
                    runs.append((sum(xs_run) / len(xs_run), cy0, cy1, _merge_ys(pts, tol=1.5)))
                cy0, cy1, pts, xs_run = y0, y1, [y0, y1], [sx]
        if cy1 - cy0 >= 18.0:
            runs.append((sum(xs_run) / len(xs_run), cy0, cy1, _merge_ys(pts, tol=1.5)))
    if not runs:
        return []
    # Group vertical runs that share a vertical band into candidate tables.
    runs.sort(key=lambda r: (r[1], r[0]))
    groups = []                                    # [y0, y1, [runs]]
    for r in runs:
        _, y0, y1, _ = r
        placed = False
        for g in groups:
            ov = min(y1, g[1]) - max(y0, g[0])
            if ov >= 0.5 * min(y1 - y0, g[1] - g[0]) and ov >= 18.0:
                g[2].append(r)
                g[0] = min(g[0], y0)
                g[1] = max(g[1], y1)
                placed = True
                break
        if not placed:
            groups.append([y0, y1, [r]])
    found = []
    for gy0, gy1, gruns in groups:
        # Deduplicate close column edges (< 8pt).
        gruns.sort(key=lambda r: r[0])
        col_runs = []
        for r in gruns:
            if col_runs and r[0] - col_runs[-1][0] < 8.0:
                if r[2] - r[1] > col_runs[-1][2] - col_runs[-1][1]:
                    col_runs[-1] = r
            else:
                col_runs.append(r)
        xs = [r[0] for r in col_runs]
        y0 = min(r[1] for r in col_runs)
        y1 = max(r[2] for r in col_runs)
        # Open-sided tables have horizontal rules extending past the outermost vertical dividers.
        h_cross = [h for h in h_lines if y0 - 3 <= h[2] <= y1 + 3
                   and h[0] < xs[-1] - 4 and h[1] > xs[0] + 4]
        if len(xs) == 1:
            h_cross = [h for h in h_cross if h[0] < xs[0] - 8 and h[1] > xs[0] + 8]
        left_ext = [h[0] for h in h_cross if h[0] < xs[0] - 8.0]
        if len(left_ext) >= 2:
            lx = min(left_ext)
            if sum(abs(x - lx) <= 4.0 for x in left_ext) >= 2:
                xs = [lx] + xs
        right_ext = [h[1] for h in h_cross if h[1] > xs[-1] + 8.0]
        if len(right_ext) >= 2:
            rx = max(right_ext)
            if sum(abs(x - rx) <= 4.0 for x in right_ext) >= 2:
                xs = xs + [rx]
        # Require at least 3 column boundaries (>= 2 columns): a lone vertical line between
        # two text columns without crossing horizontal rules stays rejected.
        if len(xs) < 3:
            continue
        bbox = (xs[0], y0, xs[-1], y1)
        if any(_center_in(bbox, t) or _center_in(t, bbox) for t in taken):
            continue
        inside = [w for w in words
                  if xs[0] - 2 <= (w[0] + w[2]) / 2 <= xs[-1] + 2
                  and y0 - 2 <= (w[1] + w[3]) / 2 <= y1 + 2]
        if not inside:
            continue
        used_cols = {max((i for i, c in enumerate(xs[:-1]) if c - 2 <= (w[0] + w[2]) / 2), default=0)
                     for w in inside}
        baselines = _merge_ys([(w[1] + w[3]) / 2 for w in inside], tol=4.0)
        if len(used_cols) < 2 or len(baselines) < 2:
            continue
        # Case 1: Horizontal rules define the row bands (including partial rules for rowspans).
        h_ys = _merge_ys([h[2] for h in h_cross], tol=2.0)
        if len(h_ys) >= 3 and h_ys[0] <= y0 + 5 and h_ys[-1] >= y1 - 5:
            n_rows, n_cols = len(h_ys) - 1, len(xs) - 1
            cell_rows = [[None] * n_cols for _ in range(n_rows)]
            for c in range(n_cols):
                xl, xr = xs[c], xs[c + 1]
                r = 0
                while r < n_rows:
                    r_start = r
                    while r + 1 < n_rows:
                        sep_y = h_ys[r + 1]
                        if any(abs(hy - sep_y) <= 2.0
                               and min(hx1, xr) - max(hx0, xl) >= 0.5 * (xr - xl)
                               for hx0, hx1, hy, _ in h_cross):
                            break
                        r += 1
                    cell_rows[r_start][c] = (xl, h_ys[r_start], xr, h_ys[r + 1])
                    r += 1
            found.append(((xs[0], h_ys[0], xs[-1], h_ys[-1]), cell_rows, xs[:-1]))
            continue
        # Case 2: Stacked vertical segments define explicit row boundaries (e.g. parts lists).
        all_pts = sorted(pt for r in col_runs for pt in r[3])
        pt_clusters = []
        for pt in all_pts:
            if pt_clusters and pt - pt_clusters[-1][-1] <= 2.0:
                pt_clusters[-1].append(pt)
            else:
                pt_clusters.append([pt])
        min_cols = max(3, (len(col_runs) + 1) // 2)
        y_stops = [sum(c) / len(c) for c in pt_clusters if len(c) >= min_cols]
        if len(y_stops) >= 3:
            cell_rows = [[(xs[i], top, xs[i + 1], bot) for i in range(len(xs) - 1)]
                         for top, bot in zip(y_stops, y_stops[1:])]
            found.append(((xs[0], y_stops[0], xs[-1], y_stops[-1]), cell_rows, xs[:-1]))
        else:
            found.append((bbox, None, xs[:-1]))
    return found


def _build_text_table(page, bbox, cols, spans, D, warnings, rules=(), adopt_right=False):
    """Build Markdown rows for a table region from word positions and column left edges."""
    x0, y0, x1, y1 = bbox
    cols = list(cols)
    page_words = D.words(page.number)
    # Unshaded/unruled columns are sometimes left out of the detected grid: adopt text
    # lines that sit directly to the right of the table on its rows as an extra column.
    right = [w for w in page_words
             if x1 - 2 <= w[0] < x1 + 120 and y0 <= (w[1] + w[3]) / 2 <= y1] if adopt_right else []
    if right:
        cols.append(min(w[0] for w in right) - 2)
        x1 = max(x1, max(w[2] for w in right))
    words = [w for w in page_words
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

    vlines = collections.defaultdict(list)            # visual lines per (column, block, line)
    for w in words:
        vlines[(col_of(w), w[5], w[6])].append(w)
    items = []
    for (ci, _, _), ws in vlines.items():
        ws.sort(key=lambda w: w[0])
        items.append((min(w[1] for w in ws), max(w[3] for w in ws), ci, ws))
    items.sort(key=lambda it: (it[0], it[2]))
    seps = _separators(rules, x0, x1)
    rows = _table_rows(items, y0, y1, seps)

    def join(text, prev_words, current, col_right):
        last = prev_words[-1]
        sp = span_of(last)
        trailing = bool(sp and sp["text"] != sp["text"].rstrip() and sp["text"].rstrip().endswith(last[4]))
        if _hyphen_candidate(text, current):
            if D.hyphen_break(page.number, text, current, warnings, " table-cell"):
                return text.rstrip()[:-1] + current
            return text + current
        if _joins_without_space(text):
            return text + current
        if not trailing and _CJK_END.search(text) and _CJK_START.match(current):
            size = sp["size"] if sp else D.body_size
            if last[2] >= col_right - 2 * size and D.wrap_kept and D.wrap_has_spaces:
                D.break_decisions[(page.number, "cjk", *_edge_tokens(last[4], current))] = ""
                return text + current                 # full line, PDF keeps spaces at word ends
            return text + D.cjk_break(page.number, text, current, warnings, " table-cell") + current
        return text + " " + current

    def cell_text(cell_items, ci):
        col_right = cols[ci + 1] if ci + 1 < len(cols) else x1
        text, prev_words, allbold, white, n = "", None, True, True, 0
        for it in sorted(cell_items, key=lambda it: it[0]):
            line = " ".join(w[4] for w in it[3])
            text = line if not text else join(text, prev_words, line, col_right)
            prev_words = it[3]
            for w in it[3]:
                sp = span_of(w)
                n += 1
                allbold &= bool(sp and _is_bold(sp))
                white &= bool(sp and sp["color"] == WHITE)
        return _escape_prose(text.replace("­", "")), (allbold and n > 0), (white and n > 0)

    grid = []
    for r in rows:
        per_col = collections.defaultdict(list)
        for it in r:
            per_col[it[2]].append(it)
        grid.append([cell_text(per_col.get(i, []), i) for i in range(len(cols))])
    first = [c for c in grid[0] if c[0]]
    internal_seps = [s for s in seps if y0 + 2 < s < y1 - 2]
    row0_bot = max((it[1] for it in rows[0]), default=y0)
    header_rule = len(internal_seps) == 1 and row0_bot - 2 <= internal_seps[0] <= row0_bot + 6
    header = bool(first) and len(grid) > 1 and (all(c[1] or c[2] for c in first) or header_rule) \
        and len(first) >= max(1, len(cols) - 1)
    out_rows = []
    for ri, r in enumerate(grid):
        cells = []
        for text, bold, _ in r:
            text = _esc_cell(text)
            cells.append(f"**{text}**" if text and (bold or (header and ri == 0)) else text)
        out_rows.append(cells)
    region = (x0, min(y0, min(w[1] for w in words)), x1, max(y1, max(w[3] for w in words)))
    return out_rows, header, region, tuple(cols[1:])


def _normalize_cells(cell_rows, sliver=15.0, spacer=8.0, snap=8.0):
    """Clean a detected cell grid. Shaded rows and cell padding make table detectors report
    sliver cells a few points wide and spacer rows a few points high, often offset from row
    to row. Merge slivers into their neighbour, drop spacer rows, and align every row to
    shared column edges so each Markdown row has the same number of cells. A clean ruled
    grid passes through unchanged."""
    rows = []
    for row in cell_rows:
        cells = sorted(tuple(c) for c in row if c)
        if not cells or max(c[3] - c[1] for c in cells) < spacer:
            continue
        merged = []
        for c in cells:
            if merged and (c[2] - c[0] < sliver or merged[-1][2] - merged[-1][0] < sliver):
                p = merged[-1]
                merged[-1] = (p[0], min(p[1], c[1]), max(p[2], c[2]), max(p[3], c[3]))
            else:
                merged.append(c)
        rows.append(merged)
    if not rows:
        return []
    edges = []                                   # shared left edges of columns
    for x in sorted(c[0] for row in rows for c in row):
        if not edges or x - edges[-1][-1] > snap:
            edges.append([x])
        else:
            edges[-1].append(x)
    lefts = [sum(e) / len(e) for e in edges]
    out = []
    for row in rows:
        aligned = [None] * len(lefts)
        for c in row:
            i = min(range(len(lefts)), key=lambda k: abs(lefts[k] - c[0]))
            if aligned[i] is None:
                aligned[i] = c
            else:                                # two cells snapped together: widen the first
                p = aligned[i]
                aligned[i] = (min(p[0], c[0]), min(p[1], c[1]), max(p[2], c[2]), max(p[3], c[3]))
        out.append(aligned)
    return out


def _extract_table(page, bounds, cell_rows, spans, D, warnings, rules=(), drawings=()):
    """Rebuild a detected grid using the positions of its actual cells."""
    cell_rows = _normalize_cells(cell_rows)
    best = max(([cell for cell in row if cell] for row in cell_rows), key=len, default=[])
    if len(best) < 2:
        return None
    columns = tuple(sorted(cell[0] for cell in best)[1:])
    words = [word for word in D.words(page.number) if _center_in(word, bounds)]
    if not words:
        return None

    def span_of(word):
        return next((span for span in spans if _center_in(word, span["bbox"])), None)

    def cell_text(cell):
        if cell is None:
            return "", False, False
        lines = collections.defaultdict(list)
        for word in words:
            if _center_in(word, cell):
                lines[word[5], word[6]].append(word)
        text, styles, previous = "", [], None
        for row in sorted(lines.values(), key=lambda row: min(word[1] for word in row)):
            row.sort(key=lambda word: word[0])
            current = " ".join(word[4] for word in row)
            row_spans = [span_of(word) for word in row]
            if previous is not None:
                prior_word, prior_span = previous
                before = prior_word[4]
                if prior_span and prior_span["text"].rstrip().endswith(before):
                    before += prior_span["text"][len(prior_span["text"].rstrip()):]
                if before == before.rstrip():
                    # Handle 1-char-per-span PDFs (e.g. browser prints) where the trailing space
                    # sits in its own span at the end of the source line.
                    try:
                        src_line = D.pages[page.number]["blocks"][prior_word[5]]["lines"][prior_word[6]]
                        lt = _line_text(src_line)
                        if lt != lt.rstrip() and lt.rstrip().endswith(before):
                            before += " "
                    except (IndexError, KeyError):
                        pass
                font_size = prior_span["size"] if prior_span else D.body_size
                full = prior_word[2] >= cell[2] - 2 * font_size
                where = " table-cell"
                if _hyphen_candidate(text, current):
                    if D.hyphen_break(page.number, text, current, warnings, where):
                        text = text.rstrip()[:-1]
                    text += current
                    styles.extend(row_spans)
                    previous = row[-1], row_spans[-1]
                    continue
                if _CJK_END.search(before) and _CJK_START.match(current) and not (full and D.wrap_kept) \
                        and before == before.rstrip():
                    text += D.cjk_break(page.number, text, current, warnings, where)
                else:
                    mixed = D.wrap_has_spaces and bool(re.search(f"[{_CJK}]", text + current))
                    sep = _wrap_sep(before, current, full and D.wrap_kept, mixed=mixed)
                    if not sep and before != before.rstrip() and not _joins_without_space(before.rstrip()):
                        sep = " "        # the PDF's trailing space is not part of the word-built text
                    if not sep and before == before.rstrip() and not _joins_without_space(before.rstrip()):
                        D.break_decisions[(page.number, "cjk", *_edge_tokens(before, current))] = ""
                    text += sep
            text += current
            styles.extend(row_spans)
            previous = row[-1], row_spans[-1]
        return (_escape_prose(text.replace("\u00ad", "")),
                bool(styles) and all(span and _is_bold(span) for span in styles),
                bool(styles) and all(span and span["color"] == WHITE for span in styles))

    grid = [[cell_text(cell) for cell in row] for row in cell_rows]
    if not any(text for row in grid for text, _, _ in row):
        return None
    first = [cell for cell in grid[0] if cell[0]]
    seps = _separators(rules, bounds[0], bounds[2])
    internal_seps = [s for s in seps if bounds[1] + 2 < s < bounds[3] - 2]
    row0_top = min((c[1] for c in cell_rows[0] if c), default=bounds[1])
    row0_bot = max((c[3] for c in cell_rows[0] if c), default=bounds[1])
    header_rule = len(internal_seps) == 1 and abs(internal_seps[0] - row0_bot) <= 3.5
    # A shaded header row (non-white fill covering row 0 but not row 1) or a thicker rule
    # directly beneath row 0 also identifies a header when the font has no bold flag.
    shaded_rects = [d["rect"] for d in drawings
                    if d.get("fill") is not None and min(d["fill"]) < 0.985]
    row0_cells = [c for c, g in zip(cell_rows[0], grid[0]) if c and g[0]]
    row1_cells = [c for c in cell_rows[1] if c] if len(cell_rows) > 1 else []
    shaded_header = bool(row0_cells and shaded_rects) and all(
        any(_center_in(c, (r.x0, r.y0, r.x1, r.y1)) and r.y1 <= row0_bot + 3 for r in shaded_rects)
        for c in row0_cells
    ) and not (row1_cells and all(
        any(_center_in(c, (r.x0, r.y0, r.x1, r.y1)) for r in shaded_rects) for c in row1_cells
    ))
    h_in = [h for h in _stroked_h_lines(drawings)
            if bounds[1] + 2 < h[2] < bounds[3] - 2
            and min(h[1], bounds[2]) - max(h[0], bounds[0]) >= 0.5 * (bounds[2] - bounds[0])]
    w_row0 = max((h[3] for h in h_in if abs(h[2] - row0_bot) <= 3.5), default=0.0)
    w_body = [h[3] for h in h_in if abs(h[2] - row0_bot) > 3.5 and h[3] > 0]
    thick_header = w_row0 >= 1.0 and bool(w_body) and w_row0 >= 1.5 * min(w_body)
    header = len(grid) > 1 and len(first) >= max(1, len(best) - 1) \
        and (all(bold or white for _, bold, white in first) or header_rule or shaded_header or thick_header)
    rows = []
    for row_index, row in enumerate(grid):
        cells = []
        for text, bold, _ in row:
            text = _esc_cell(text)
            cells.append(f"**{text}**" if text and (bold or (header and row_index == 0)) else text)
        rows.append(cells)
    return rows, header, bounds, columns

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
    if not texts:
        return False
    sps = _nonblank_spans(lines)
    if not sps:
        return False
    # Dedicated monospace blocks (in a document whose body is proportional) are code/query
    # listings even when they contain CJK search terms, long lines, or ellipses ("...").
    if not _is_mono_font(D.body_sig[0]) and all(_is_mono(sp) for sp in sps):
        if len(texts) >= 2:
            return True
        # a single monospace line that ends like a sentence is a printed string, not code
        if re.search(r"[.!?。]$", texts[0]):
            return False
        return any(ch in texts[0] for ch in ("\\", "/", "=", "_", "{", "}", "[", "]", " -"))
    if len(texts) < 3 or any(_BULLET_RE.match(t) for t in texts):
        return False
    # enumerated items (①, 가., 1.) and CJK prose in a non-body font are text, not code
    if any(_ITEM_RE.match(t) for t in texts) or any(re.search(f"[{_CJK}]", t) for t in texts):
        return False
    if sum(len(t) for t in texts) / len(texts) > 40:
        return False
    if any(t.endswith(".") for t in texts):
        return False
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


def _para_md(lines, separator=None) -> str:
    lines = [l for l in lines if _line_text(l).strip()]
    first_bold = lines and all(_is_bold(sp) for sp in lines[0]["spans"] if sp["text"].strip())
    second_bold = len(lines) > 1 and all(_is_bold(sp) for sp in lines[1]["spans"] if sp["text"].strip())
    if len(lines) > 1 and first_bold and not second_bold:
        text = spans_to_md(lines[:1]) + "\n" + spans_to_md(lines[1:], separator=separator)
    else:
        text = spans_to_md(lines, separator=separator)
    if re.match(rf"^(\*+)?\s*[{BULLETS}]", text):
        parts = [p.strip() for p in re.split(rf"\s*[{BULLETS}]\s*", text) if p.strip()]
        text = "\n".join("- " + p for p in parts)
    elif re.match(r"^1\. ", text) and re.search(r" 2\. [A-Z]", text):
        text = re.sub(r" (?=\d+\. [A-Z])", "\n", text)
    return text


def _first_word_width(line) -> float:
    """Approximate printed width of the first word of a line, from its first span's box."""
    sp = next((s for s in line["spans"] if s["text"].strip()), None)
    if sp is None:
        return 0.0
    text = sp["text"].lstrip()
    word = re.match(r"\S+", text).group(0)
    return (sp["bbox"][2] - sp["bbox"][0]) * min(1.0, len(word) / max(1, len(text)))


def _hard_break(prev, line, box) -> bool:
    """True when the line before ``line`` ended early on purpose: inside a drawn box, the first
    word of the next line would still have fitted on it, so no wrapping put the break there."""
    if _line_text(prev).rstrip().endswith(("-", chr(0xAD))):
        return False
    size = max((sp["size"] for sp in prev["spans"]), default=10)
    pad = max(0.0, prev["bbox"][0] - box[0])
    inner_right = box[2] - pad
    return inner_right - prev["bbox"][2] >= _first_word_width(line) + 0.3 * size


def _ends_full(D: "_Doc", pno: int, line, box=None) -> bool:
    """Whether a line runs to the edge of its text area: the column, or inside a drawn box the
    box's inner edge (a short line in a box ended on purpose even if it is the column's widest)."""
    if box is None:
        return D._is_full(pno, line)
    size = max((sp["size"] for sp in line["spans"]), default=10)
    inner_right = box[2] - max(0.0, line["bbox"][0] - box[0])
    return line["bbox"][2] >= inner_right - 2 * size


def _split_items(D: "_Doc", pno: int, lines, box=None):
    """Split a block's lines where a line starts with an item marker (①, 1., [1], 가., •, …) and the
    previous line ended early, or the marker starts a bracketed reference / outdents back left.
    Inside a drawn box (``box``), lines are also split where the previous line ended early on
    purpose (a deliberate line break in a slide or card)."""
    groups = [[lines[0]]]
    for prev, line in zip(lines, lines[1:]):
        t = _line_text(line)
        if _ITEM_RE.match(t) and (
                _ITEM_RE.match(_line_text(groups[-1][0])) or not D._is_full(pno, prev)
                or _REF_ITEM_RE.match(t) or line["bbox"][0] < prev["bbox"][0] - 3)                 or box is not None and _hard_break(prev, line, box):
            groups.append([line])
        else:
            groups[-1].append(line)
    return groups


def _merge_inline_blocks(blocks, fills, regions):
    """Merge lines or blocks that PyMuPDF split horizontally on the same visual baseline
    (for example around a tall inline radical or math glyph whose bounding box extends higher
    than surrounding text)."""
    def boxes(b):
        return frozenset(i for i, f in enumerate(fills) if _inside(b["bbox"], f))

    def dom_origin_y(line):
        ys = [sp["origin"][1] for sp in line["spans"]
              if sp["text"].strip() and "origin" in sp]
        if not ys:
            return (line["bbox"][1] + line["bbox"][3]) / 2
        ys.sort()
        return ys[len(ys) // 2]

    def is_single_symbol(line) -> bool:
        t = _line_text(line).strip()
        return len(t) == 1 and not t.isalnum()

    def same_row(a, b) -> bool:
        h_a, h_b = a["bbox"][3] - a["bbox"][1], b["bbox"][3] - b["bbox"][1]
        h_min = min(h_a, h_b)
        if h_min <= 0:
            return False
        ov = min(a["bbox"][3], b["bbox"][3]) - max(a["bbox"][1], b["bbox"][1])
        if ov < 0.45 * h_min:
            return False
        return abs(dom_origin_y(a) - dom_origin_y(b)) <= 3.5 or is_single_symbol(a) or is_single_symbol(b)

    def join_lines(left_l, right_l):
        sps = left_l["spans"] + right_l["spans"]
        return dict(left_l, spans=sps, bbox=(
            min(left_l["bbox"][0], right_l["bbox"][0]),
            min(left_l["bbox"][1], right_l["bbox"][1]),
            max(left_l["bbox"][2], right_l["bbox"][2]),
            max(left_l["bbox"][3], right_l["bbox"][3]),
        ))

    # First merge horizontally adjacent same-baseline lines within each block.
    cleaned = []
    for b in blocks:
        if b["type"] or any(_center_in(b["bbox"], g) for g in regions):
            cleaned.append(b)
            continue
        new_lines = []
        for l in b["lines"]:
            if not _line_text(l).strip():
                continue
            if new_lines and same_row(new_lines[-1], l) \
                    and -1.0 <= l["bbox"][0] - new_lines[-1]["bbox"][2] <= 12:
                new_lines[-1] = join_lines(new_lines[-1], l)
            else:
                new_lines.append(l)
        cleaned.append(dict(b, lines=new_lines) if new_lines else b)

    # Next merge a single-line block sitting immediately left of the next block's first line.
    out = []
    for b in cleaned:
        prev = out[-1] if out else None
        if prev is not None and not prev["type"] and not b["type"] \
                and not any(_center_in(x["bbox"], g) for x in (prev, b) for g in regions) \
                and boxes(prev) == boxes(b):
            plines = [l for l in prev["lines"] if _line_text(l).strip()]
            blines = [l for l in b["lines"] if _line_text(l).strip()]
            if len(plines) == 1 and blines and same_row(plines[0], blines[0]) \
                    and -1.0 <= blines[0]["bbox"][0] - plines[0]["bbox"][2] <= 12:
                merged_first = join_lines(plines[0], blines[0])
                all_lines = [merged_first] + blines[1:]
                out[-1] = dict(b, lines=all_lines, bbox=(
                    min(l["bbox"][0] for l in all_lines),
                    min(l["bbox"][1] for l in all_lines),
                    max(l["bbox"][2] for l in all_lines),
                    max(l["bbox"][3] for l in all_lines),
                ))
                continue
        out.append(b)
    return out


def _merge_mono_blocks(D: "_Doc", blocks, regions):
    """Coalesce vertically consecutive monospace-only blocks (e.g. code/query listings where
    the PDF writer emitted each line as its own block) into one code block."""
    if _is_mono_font(D.body_sig[0]):
        return blocks

    def is_mono_block(b) -> bool:
        if b["type"] or any(_center_in(b["bbox"], g) for g in regions):
            return False
        sps = _nonblank_spans(b["lines"])
        return bool(sps) and all(_is_mono(sp) for sp in sps)

    out = []
    for b in blocks:
        prev = out[-1] if out else None
        if prev is not None and is_mono_block(prev) and is_mono_block(b):
            pl = [l for l in prev["lines"] if _line_text(l).strip()][-1]
            nl = [l for l in b["lines"] if _line_text(l).strip()][0]
            size = max(sp["size"] for sp in pl["spans"])
            nsize = max(sp["size"] for sp in nl["spans"])
            # consecutive lines of one listing sit at normal line spacing; monospace lines set
            # apart by a blank line or more are separate strings, not one code block
            if abs(size - nsize) < 0.8 and -2 <= nl["bbox"][1] - pl["bbox"][3] < size:
                bb = prev["bbox"]
                out[-1] = dict(prev, lines=prev["lines"] + b["lines"],
                               bbox=(min(bb[0], b["bbox"][0]), bb[1],
                                     max(bb[2], b["bbox"][2]), max(bb[3], b["bbox"][3])))
                continue
        out.append(b)
    return out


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
            heights = [line["bbox"][3] - line["bbox"][1] for line in (pl, nl)]
            # Horizontal text scaling changes the font size reported by PyMuPDF.
            similar_size = abs(size - nsize) < 0.6 or abs(heights[0] - heights[1]) < 1
            left = min(l["bbox"][0] for l in prev["lines"] if _line_text(l).strip())
            pt, nt = _line_text(pl), _line_text(nl)
            ends_sentence = re.search(r"[.!?。！？][\"'”’)\]]*\s*$", pt)
            # A Korean sentence ending syllable (다. / 가.) wrapped onto the next line is prose,
            # not a Korean alphabetical list marker, unless the block itself began with one.
            ko_wrap = bool(_KO_ITEM_RE.match(nt) and _CJK_END.search(pt.rstrip())
                           and not _KO_ITEM_RE.match(_line_text(first(prev))))
            not_item = not _ITEM_RE.match(nt) or ko_wrap
            mid_pl = (pl["bbox"][0] + pl["bbox"][2]) / 2
            mid_nl = (nl["bbox"][0] + nl["bbox"][2]) / 2
            centered = abs(mid_pl - mid_nl) <= 3 and abs(mid_pl - D.doc[pno].rect.width / 2) <= 15 \
                and nl["bbox"][0] > pl["bbox"][0] + 3 and nl["bbox"][2] < pl["bbox"][2] - 3
            aligned = abs(nl["bbox"][0] - left) <= 3 or centered
            vgap = nl["bbox"][1] - pl["bbox"][3]
            vclose = (-2 <= vgap < 0.8 * size) or (
                nl["bbox"][1] > pl["bbox"][1] + 0.4 * size and -0.5 * size <= vgap < 0.8 * size)
            if D._is_full(pno, pl) and not ends_sentence and not_item \
                    and similar_size and vclose and aligned \
                    and D.heading_level(pl) == D.heading_level(nl) and boxes(prev) == boxes(b):
                bb = prev["bbox"]
                out[-1] = dict(prev, lines=prev["lines"] + b["lines"],
                               bbox=(min(bb[0], b["bbox"][0]), bb[1], max(bb[2], b["bbox"][2]), b["bbox"][3]))
                continue
        out.append(b)
    return out


def _column_bands(blocks, width, size, regions):
    """Find bands where two aligned sets of prose lines sit across a gutter."""
    body = [b for b in blocks if not b["type"]
            and not any(_center_in(b["bbox"], region) for region in regions)]
    paragraphs = [b["bbox"] for b in body if len(b["lines"]) > 1]
    lines = [line["bbox"] for b in body for line in b["lines"]]
    bands = set()
    for left in paragraphs:
        if left[0] >= width * 0.3:
            continue
        for right in paragraphs:
            if not width * 0.4 < right[0] < width * 0.75 or right[0] - left[2] < size * 2:
                continue
            if min(left[3], right[3]) - max(left[1], right[1]) < size:
                continue
            gutter = (left[2] + right[0]) / 2
            spanning = [rect for rect in lines if rect[0] < gutter and rect[2] >= right[0] + size]
            top = max((rect[3] for rect in spanning if rect[3] <= min(left[1], right[1])), default=0)
            bottom = min((rect[1] for rect in spanning if rect[1] >= max(left[3], right[3])),
                         default=float("inf"))
            bands.add((top, bottom, gutter))
    return sorted(bands)


def _split_column_blocks(blocks, bands):
    for block in blocks:
        top = block["bbox"][1]
        gutter = next((x for y0, y1, x in bands if y0 <= top < y1), None)
        if block["type"] or gutter is None:
            yield block
            continue
        columns = ([], [])
        for line in block["lines"]:
            columns[line["bbox"][0] >= gutter].append(line)
        for lines in columns:
            if lines:
                rect = pymupdf.Rect(lines[0]["bbox"])
                for line in lines[1:]:
                    rect |= pymupdf.Rect(line["bbox"])
                yield dict(block, bbox=tuple(rect), lines=lines)


# --------------------------------------------------------------------------- conversion

def _text_panels(page, drawings, words):
    """Drawn boxes that frame text: shaded (not white) or outlined rectangles of card size that
    contain at least one word. Returns ``(panels, all_boxes)`` where ``all_boxes`` also keeps
    narrower filled/outlined rectangles (such as narrow shaded table header cells) so touching
    table cells are not mistaken for separated side-by-side cards."""
    area = page.rect.width * page.rect.height
    out = []
    all_boxes = []
    for d in drawings:
        r = d["rect"]
        if r.width < 10 or r.height < 12 or r.width * r.height > 0.6 * area:
            continue
        fill, op = d.get("fill"), d.get("fill_opacity")
        filled = fill is not None and min(fill) < 0.985 and (op is None or op > 0.05)
        outlined = "s" in (d.get("type") or "") and d.get("color") is not None and (d.get("width") or 0) > 0
        if not (filled or outlined):
            continue
        rect = (r.x0, r.y0, r.x1, r.y1)
        if not any(all(abs(a - b) <= 2 for a, b in zip(rect, o)) for o in all_boxes):
            all_boxes.append(rect)
        if r.width < 60 or r.height < 20:
            continue
        if any(all(abs(a - b) <= 2 for a, b in zip(rect, o)) for o in out):
            continue
        if any(rect[0] <= (w[0] + w[2]) / 2 <= rect[2] and rect[1] <= (w[1] + w[3]) / 2 <= rect[3]
               for w in words):
            out.append(rect)
    return out, all_boxes


def _side_by_side(panels, all_boxes=()):
    """Panels that sit next to another panel: overlapping vertically by at least half the
    shorter one and separated horizontally by a visible empty gap. Touching table cells
    (including narrow shaded cells bridging two wider cells) do not qualify."""
    found = set()
    for i, a in enumerate(panels):
        # the nearest panel to the right on the same band; a gap to it separates the two
        right = [(b[0], j) for j, b in enumerate(panels)
                 if j != i and b[0] > a[0] + 2
                 and min(a[3], b[3]) - max(a[1], b[1]) >= 0.5 * min(a[3] - a[1], b[3] - b[1])]
        if right:
            x, j = min(right)
            if x >= a[2] + 4:
                # If another filled/outlined box sits in the gap touching ``a`` on the same band
                # (e.g. a narrow <60pt shaded table header cell), ``a`` and ``b`` are table cells.
                bridged = any(
                    bx0 <= a[2] + 3 and bx1 >= a[2] + 4 and bx0 < x
                    and min(a[3], by1) - max(a[1], by0) >= 0.5 * min(a[3] - a[1], by1 - by0)
                    for bx0, by0, bx1, by1 in all_boxes
                    if not all(abs(p - q) <= 2 for p, q in zip((bx0, by0, bx1, by1), a))
                )
                if not bridged:
                    found.update((i, j))
    return [panels[i] for i in sorted(found)]


def _spans_panels(bounds, panels, all_boxes=()):
    """True when a table candidate covers two side-by-side panels."""
    x0, y0, x1, y1 = bounds
    inside = [p for p in panels
              if p[0] >= x0 - 3 and p[2] <= x1 + 3 and p[1] >= y0 - 3 and p[3] <= y1 + 3
              or _center_in(p, bounds)]
    return len(_side_by_side(inside, all_boxes)) >= 2


def _xy_cut(units):
    """Order (rect, payload) units for reading: split into rows along horizontal gaps, rows
    into columns along vertical gaps, recursively; units that cannot be separated keep top-down,
    left-to-right order."""
    if len(units) <= 1:
        return [p for _, p in units]
    for axis in (1, 0):                                  # rows first, then columns
        ordered = sorted(units, key=lambda u: (u[0][axis], u[0][1 - axis]))
        groups, end = [], None
        for u in ordered:
            if groups and u[0][axis] < end - 1:
                groups[-1].append(u)
                end = max(end, u[0][axis + 2])
            else:
                groups.append([u])
                end = u[0][axis + 2]
        if len(groups) > 1:
            return [p for g in groups for p in _xy_cut(g)]
    return [p for _, p in sorted(units, key=lambda u: (round(u[0][1]), u[0][0]))]


def _panel_order(items, panels):
    """Reading order for a page laid out in boxes: each box is read as a whole, boxes in a row
    from left to right, columns of boxes top to bottom. Items record their box so that call-outs
    from different boxes are not merged into one quote."""
    def rect(it):
        return (it["x"], it["y"], max(it.get("x1", it["x"] + 1), it["x"] + 1),
                max(it.get("y1", it["y"] + 1), it["y"] + 1))

    # Group items by top-level (outermost) panels so nested sub-cards inside side-by-side
    # cards stay together as one card instead of interleaving row-by-row across cards, while
    # still tagging each item with its smallest enclosing box so sub-card quotes stay separate.
    top_panels = [p for p in panels
                  if not any(_inside(p, q, tol=3) and not all(abs(a - b) <= 2 for a, b in zip(p, q))
                             for q in panels)]

    def smallest_box(it):
        x0, y0, x1, y1 = rect(it)
        hits = [p for p in panels if p[0] - 3 <= x0 and x1 <= p[2] + 3 and p[1] - 3 <= y0 and y1 <= p[3] + 3]
        return min(hits, key=lambda p: (p[2] - p[0]) * (p[3] - p[1])) if hits else None

    def outer_box(it):
        x0, y0, x1, y1 = rect(it)
        hits = [p for p in top_panels if p[0] - 3 <= x0 and x1 <= p[2] + 3 and p[1] - 3 <= y0 and y1 <= p[3] + 3]
        return min(hits, key=lambda p: (p[2] - p[0]) * (p[3] - p[1])) if hits else None

    members, units = {}, []
    for it in items:
        sbox = smallest_box(it)
        if sbox is not None:
            it["box"] = panels.index(sbox)
        obox = outer_box(it)
        if obox is None:
            units.append((rect(it), [it]))
        else:
            members.setdefault(obox, []).append(it)
    for box, its in members.items():
        inner = _xy_cut([(rect(it), it) for it in its])
        units.append((box, inner))
    return [it for group in _xy_cut(units) for it in group]


def _merge_inline_headings(items):
    """Merge adjacent headings on the same baseline (e.g. a number in 20pt followed by a
    title in 14pt on one line, or a circular numbered badge immediately left of a heading)
    into a single heading using the more prominent level."""
    out = []
    for it in items:
        if it["kind"] == "heading":
            merged = False
            for prev in out:
                if prev["kind"] != "heading" or prev.get("callout") != it.get("callout"):
                    continue
                h_min = min(prev["y1"] - prev["y"], it["y1"] - it["y"])
                ov = min(prev["y1"], it["y1"]) - max(prev["y"], it["y"])
                if h_min <= 0 or ov < 0.5 * h_min:
                    continue
                left, right = (prev, it) if prev["x"] <= it["x"] else (it, prev)
                if -2 <= right["x"] - left["x1"] <= 20:
                    lv_a, lv_b = left["level"], right["level"]
                    level = min(lv_a, lv_b) if (lv_a and lv_b) else max(lv_a, lv_b)
                    prev["text"] = f"{left['text']} {right['text']}".strip()
                    prev["level"] = level
                    prev["x"] = min(prev["x"], it["x"])
                    prev["y"] = min(prev["y"], it["y"])
                    prev["x1"] = max(prev["x1"], it["x1"])
                    prev["y1"] = max(prev["y1"], it["y1"])
                    merged = True
                    break
            if merged:
                continue
        out.append(it)

    # Also fold a standalone numeric badge ("1", "**2**") sitting immediately to the left of a
    # heading on the same baseline into that heading.
    drop = set()
    for i, it in enumerate(out):
        if it["kind"] != "para" or "\n" in it["text"]:
            continue
        raw = it["text"].strip("*").strip()
        if not re.fullmatch(r"\d{1,2}", raw):
            continue
        for j, h in enumerate(out):
            if j == i or h.get("callout"):
                continue
            # a heading, or a one-line bold label (a card title) on the same line
            label = h["kind"] == "para" and re.fullmatch(r"\*\*[^*\n]+\*\*", h["text"])
            if not label and (h["kind"] != "heading" or h["level"] < 1):
                continue
            h_min = min(it["y1"] - it["y"], h["y1"] - h["y"])
            ov = min(it["y1"], h["y1"]) - max(it["y"], h["y"])
            if h_min > 0 and ov >= 0.45 * h_min and 0 <= h["x"] - it.get("x1", it["x"]) <= 30:
                h["text"] = f"**{raw} {h['text'][2:-2]}**" if label else f"{raw} {h['text']}".strip()
                h["x"] = min(h["x"], it["x"])
                drop.add(i)
                break
    return [it for i, it in enumerate(out) if i not in drop]


_SPACING_MOD_RE = re.compile(r"[^\W\d_][\u02d8-\u02dd]|[\u02d8-\u02dd][^\W\d_]")


def convert(pdf_bytes: bytes, options: Options | None = None) -> Result:
    opts = options or Options()
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    D = _Doc(doc, opts)
    res = Result(markdown="", warnings=list(D.table_warnings))
    blocks: list[dict] = []          # rendered in order at the end
    figno = 0
    removed_images = 0

    for pno, (page, d) in enumerate(zip(doc, D.pages)):
        items = []
        spans = [sp for b in d["blocks"] if not b["type"] for l in b["lines"] for sp in l["spans"]]
        drawings = D.drawings[pno]
        regions = []
        ruled, rules, vruled, banded, detected, fallback, _, panels, side_by_side, all_boxes = D.page_tables[pno]
        # explicit ruled grids, vertical-rule tables, and shaded-band zebra tables use their
        # drawn columns; other detected tables use text geometry; horizontal-rule tables are
        # found here when no detector did
        jobs = [(b, c, "ruled") for b, c in ruled] \
            + [(b, (cells, cols), "vruled") for b, cells, cols in vruled] \
            + [(b, (cells, cols), "vruled") for b, cells, cols in banded] \
            + [(t.bbox, t, "detected") for t in detected] \
            + [(b, c, "rules") for b, c in fallback]
        # separate boxes set side by side (cards on a slide) are a layout, not a table
        for bounds, data, kind in jobs:
            if side_by_side and _spans_panels(bounds, side_by_side, all_boxes):
                continue
            if kind == "ruled":
                got = _extract_table(page, bounds, data, spans, D, res.warnings, rules, drawings)
            elif kind == "vruled":
                cells, cols = data
                got = (_extract_table(page, bounds, cells, spans, D, res.warnings, rules, drawings)
                       if cells is not None
                       else _build_text_table(page, bounds, cols, spans, D, res.warnings, rules))
            elif kind == "detected":
                got = _extract_detected_table(page, data, spans, D, res.warnings, rules)
            else:
                got = _build_text_table(page, bounds, data, spans, D, res.warnings, rules)
            if not got:
                continue
            rows, header, region, columns = got
            regions.append(region)
            items.append(dict(kind="table", y=region[1], x=region[0], x1=region[2], y1=region[3],
                              rows=rows, header=header, columns=columns))

        fills = []
        for dr in drawings:
            r = dr["rect"]
            # shaded boxes become call-outs; a white fill (e.g. a table row background) is invisible
            if dr.get("fill") is not None and min(dr["fill"]) < 0.985 and r.width > 200 and r.height > 25 \
                    and r.width * r.height < 0.6 * page.rect.width * page.rect.height \
                    and not any(_inside(tuple(r), g) for g in regions):
                fills.append(tuple(r))

        gap = max(30.0, D.body_size * 3)
        separator = D.wrap_separator(pno, res.warnings)
        bands = _column_bands(d["blocks"], page.rect.width, D.body_size, regions + fills)
        if bands:
            D.measure_columns(pno, bands, regions + fills)
        page_blocks = list(_split_column_blocks(d["blocks"], bands))
        page_blocks = _merge_inline_blocks(page_blocks, fills, regions)
        page_blocks = _merge_mono_blocks(D, page_blocks, regions)
        for b in _merge_wrapped_blocks(D, pno, page_blocks, fills, regions):
            bb = b["bbox"]
            if b["type"] == 1:
                if opts.remove_images:
                    removed_images += 1
                    continue
                figno += 1
                ext = b.get("ext", "png")
                items.append(dict(kind="image", y=bb[1], x=bb[0], x1=bb[2], y1=bb[3], n=figno, ext=ext,
                                  data=b["image"], page=pno + 1))
                continue
            lines = []
            for l in b["lines"]:
                if not _line_text(l).strip() or D.is_running(page, l):
                    continue
                if any(_center_in(l["bbox"], g) for g in regions):
                    kept_sps = [sp for sp in l["spans"]
                                if sp["text"].strip() and not any(_center_in(sp["bbox"], g) for g in regions)]
                    if not kept_sps:
                        continue
                    l = dict(l, spans=kept_sps, bbox=(
                        min(s["bbox"][0] for s in kept_sps),
                        min(s["bbox"][1] for s in kept_sps),
                        max(s["bbox"][2] for s in kept_sps),
                        max(s["bbox"][3] for s in kept_sps),
                    ))
                lines.append(l)
            if not lines:
                continue
            callout = any(_inside(bb, f) for f in fills)
            # multi-column rows: text on one baseline separated by wide gaps (e.g. a contents list)
            vrows = _visual_rows(lines, gap)
            if not callout and all(len(cells) >= 2 for _, cells in vrows):
                for y, cells in vrows:
                    row_spans = [sp for c in cells for sp in c]
                    row_y1 = max(sp["bbox"][3] for sp in row_spans)
                    row_x0 = min(sp["bbox"][0] for sp in row_spans)
                    row_x1 = max(sp["bbox"][2] for sp in row_spans)
                    row_line = {"bbox": (row_x0, y, row_x1, row_y1), "spans": row_spans}
                    items.append(dict(kind="cols", y=y, x=row_x0, x1=row_x1, y1=row_y1,
                                      end_full=D._is_full(pno, row_line),
                                      end_space=_line_text(row_line) != _line_text(row_line).rstrip(),
                                      cells=[_esc_cell(spans_to_md([{"spans": c}])) for c in cells]))
                continue
            # split the block into runs of lines that share the same heading level
            prose_block = D._is_nonbold_prose_block(lines)
            groups = []
            for l in lines:
                lv = None if (prose_block and not all(_is_bold(s) for s in _nonblank_spans([l]))) \
                    else D.heading_level(l)
                if groups and groups[-1][0] == lv:
                    groups[-1][1].append(l)
                else:
                    groups.append([lv, [l]])
            for lv, gl in groups:
                y, x = gl[0]["bbox"][1], gl[0]["bbox"][0]
                if lv is not None:
                    items.append(dict(kind="heading", y=y, x=x,
                                       x1=max(l["bbox"][2] for l in gl),
                                       y1=max(l["bbox"][3] for l in gl),
                                       end_full=D._is_full(pno, gl[-1]),
                                       level=lv,
                                       text=spans_to_md(gl, markup=False, separator=separator), callout=callout))
                elif (not callout or (not _is_mono_font(D.body_sig[0]) and all(_is_mono(sp) for sp in _nonblank_spans(gl)))) \
                        and _looks_like_code(D, gl):
                    items.append(dict(kind="code", y=y, x=x, x1=max(l["bbox"][2] for l in gl),
                                       y1=gl[-1]["bbox"][3], text=_code_md(gl)))
                else:
                    prev_item = None
                    box = min((p for p in panels if _inside(bb, p)),
                              key=lambda p: (p[2] - p[0]) * (p[3] - p[1]), default=None)
                    for part in _split_items(D, pno, gl, box):
                        text = _para_md(part, separator)
                        last = part[-1]
                        # consecutive Markdown list items ("1." / "-") stay together as one list
                        pm = prev_item and _NUM_ITEM_RE.match(prev_item["text"].split("\n")[-1])
                        tm = _NUM_ITEM_RE.match(text)
                        if pm and tm and (pm.group(0) == "- ") == (tm.group(0) == "- "):
                            prev_item["text"] += "\n" + text
                            prev_item.update(y1=last["bbox"][3],
                                             x1=max(prev_item["x1"], max(l["bbox"][2] for l in part)),
                                             end_full=_ends_full(D, pno, last, box),
                                             end_space=_line_text(last) != _line_text(last).rstrip())
                            continue
                        kind = "callout" if callout else "para"
                        if kind == "para" and part[0]["bbox"][1] > page.rect.height * 0.92:
                            kind = "margin"
                        prev_item = dict(kind=kind, y=part[0]["bbox"][1],
                                         x=part[0]["bbox"][0], x1=max(l["bbox"][2] for l in part),
                                         text=text, y1=last["bbox"][3],
                                         end_full=_ends_full(D, pno, last, box),
                                         end_space=_line_text(last) != _line_text(last).rstrip())
                        items.append(prev_item)

        # Warn if the visible PDF text layer contains a standalone spacing modifier inside a word.
        for b in d["blocks"]:
            if b["type"]:
                continue
            for l in b["lines"]:
                lt = _line_text(l)
                m = _SPACING_MOD_RE.search(lt)
                if m:
                    word = next((w for w in lt.split() if m.group(0) in w), m.group(0))
                    res.warnings.append(
                        f"page {pno + 1}: unusual spacing modifier in PDF text layer ({word!r}); kept as printed")
                    break
            else:
                continue
            break

        items = _merge_inline_headings(items)
        items.sort(key=lambda it: (round(it["y"]), it["x"]))
        if side_by_side:
            # a page laid out in boxes: read box by box, rows of boxes left to right
            items = _panel_order(items, panels)
            bands = []
        for top, bottom, gutter in bands:
            positions = [i for i, item in enumerate(items) if top <= item["y"] < bottom]
            ordered = sorted((items[i] for i in positions),
                             key=lambda item: (item["x"] >= gutter, round(item["y"]), item["x"]))
            for i, item in zip(positions, ordered):
                items[i] = item
        if opts.page_markers:
            blocks.append(dict(kind="marker", text=f"<!-- Page {pno + 1} -->", page=pno + 1))
        first_body = True
        for it in items:
            it["page"] = pno + 1
            it["first_on_page"] = first_body and it["kind"] != "margin"
            first_body &= it["kind"] == "margin"
            blocks.append(it)

    blocks = _postprocess(blocks, D, opts, res)
    res.markdown = _render(blocks, D, opts, res)
    res.stats = verify(pdf_bytes, res.markdown, D, omitted=res.omitted)
    res.stats["pages"] = len(doc)
    res.stats["images"] = figno
    res.stats["removed_images"] = removed_images
    res.stats["tables"] = sum(1 for b in blocks if b["kind"] == "table")
    res.stats["line_breaks"] = dict(D.break_counts)
    # Hidden text is reported once, through stats["hidden_words"] / stats["hidden_pages"]
    # (the web page and the command line print their own summary), not as a warning.
    return res


def _prev_content(out):
    for j in range(len(out) - 1, -1, -1):
        if out[j]["kind"] not in ("marker", "margin"):
            return j
    return None


def _postprocess(blocks, D: _Doc, opts: Options, res: Result):
    # First coalesce consecutive column-split rows ("cols") into cols_table blocks, and demote
    # single-row or equation-numbered rows (e.g. display equations or a single justified line)
    # back to plain paragraphs before paragraph merging runs.
    coalesced: list[dict] = []
    for b in blocks:
        if b["kind"] == "cols":
            prev = coalesced[-1] if coalesced else None
            if prev and prev["kind"] == "cols_table" and prev["page"] == b["page"] \
                    and len(prev["rows"][0]) == len(b["cells"]):
                prev["rows"].append(b["cells"])
                prev["y1"] = max(prev["y1"], b.get("y1", b["y"]))
                prev["end_full"] = b.get("end_full", False)
                prev["end_space"] = b.get("end_space", False)
            else:
                coalesced.append(dict(
                    kind="cols_table", rows=[b["cells"]], page=b["page"],
                    y=b["y"], y1=b.get("y1", b["y"]), x=b.get("x", 0.0),
                    end_full=b.get("end_full", False), end_space=b.get("end_space", False),
                    first_on_page=b.get("first_on_page", False),
                ))
            continue
        coalesced.append(b)

    norm_blocks: list[dict] = []
    for b in coalesced:
        if b["kind"] == "cols_table":
            rows = b["rows"]
            eq_rows = all(len(r) >= 2 and _EQ_TAG_RE.match(r[-1].strip("*")) for r in rows)
            if len(rows) == 1 or eq_rows:
                text = "\n".join(" ".join(c.replace(r"\|", "|") for c in r if c) for r in rows)
                norm_blocks.append(dict(
                    kind="para", page=b["page"], y=b["y"], y1=b["y1"], x=b["x"],
                    text=text, end_full=b["end_full"], end_space=b["end_space"],
                    first_on_page=b["first_on_page"],
                ))
                continue
        norm_blocks.append(b)

    out: list[dict] = []
    for b in norm_blocks:
        j = _prev_content(out)
        prev = out[j] if j is not None else None
        # table continued from the previous page
        if b["kind"] == "table" and prev and prev["kind"] == "table" and opts.merge_split_tables \
                and b["first_on_page"] and prev.get("end_page", prev["page"]) == b["page"] - 1 \
                and b["header"] and prev["header"] and b["rows"][0] == prev["rows"][0] \
                and len(b["columns"]) == len(prev["columns"]) \
                and all(abs(a - c) <= 6 for a, c in zip(b["columns"], prev["columns"])):
            res.omitted.append(" ".join(b["rows"][0]))
            prev["rows"].extend(b["rows"][1:])
            prev["end_page"] = b["page"]
            continue
        # paragraph split by a page/column break, wrapped reference, split italic caption
        if b["kind"] == "para" and prev and prev["kind"] == "para" and "\n" not in prev["text"]:
            a, c = prev["text"], b["text"]
            merged = None
            same_page = prev["page"] == b["page"]
            vgap = b["y"] - prev["y1"]
            vclose = (-2 <= vgap < D.body_size * 0.8) or (
                b["y"] > prev["y"] + 0.4 * D.body_size and -0.5 * D.body_size <= vgap < D.body_size * 0.8)
            close = same_page and abs(prev["x"] - b["x"]) <= 3 and vclose
            page_break = b["first_on_page"] and prev.get("end_page", prev["page"]) == b["page"] - 1
            if (close or page_break) and prev.get("end_full") and re.search(r"https?://\S+$", a) \
                    and not prev.get("end_space") and not _ITEM_RE.match(c) \
                    and not c.startswith(("-", "[", "(")) \
                    and re.match(r"^[A-Za-z0-9%._~:/?#\[\]@!$&'()*+,;=-]+", c):
                merged = a + c
                if not _joins_without_space(a):
                    D.break_decisions[(prev.get("end_page", prev["page"]) - 1, "cjk", *_edge_tokens(a, c))] = ""
            elif (close or page_break) and (
                    re.search(r"[A-Za-z0-9,;:\-–(]$", a) or (prev.get("end_full") and a.endswith("."))) \
                    and re.match(r"[a-z(]", c):
                if _hyphen_candidate(a, c) and D.hyphen_break(prev.get("end_page", prev["page"]) - 1, a, c, res.warnings):
                    merged = a[:-1] + c
                else:
                    merged = a + _wrap_sep(a, c, False) + c
            elif re.search(r"(?<!\*)\*$", a) and re.match(r"\*(?!\*)", c) and not re.search(r"[.!?:]\*$", a) \
                    and prev["page"] == b["page"]:
                merged = a[:-1] + " " + c[1:]
            elif (close or page_break) and prev.get("end_full") and _CJK_START.match(c) \
                    and (not _ITEM_RE.match(c) or (_KO_ITEM_RE.match(c) and not _KO_ITEM_RE.match(a))) \
                    and re.search(f"[{_CJK},·、)\\]」』]$", a):
                # CJK text continued in the next block or on the next page
                if D.wrap_kept or prev.get("end_space") or not _CJK_END.search(a):
                    sep = "" if (D.wrap_kept and not prev.get("end_space") and _CJK_END.search(a)) else " "
                else:                                   # no trailing-space evidence in this PDF
                    sep = D.cjk_break(prev.get("end_page", prev["page"]) - 1, a, c, res.warnings)
                merged = a + sep + c
            elif prev["page"] == b["page"] and re.match(r"(\[\d+\]|\d+\.|-)\s", a) \
                    and not re.match(r"\[\d|\d+\.\s|[-#>|]", c) \
                    and 4 < b["x"] - prev["x"] < 40 and -2 <= b["y"] - prev.get("y1", b["y"]) < D.body_size * 0.9:
                # hanging-indent continuation (references, numbered items, bulleted items)
                if re.search(r"https?://\S+$", a) and not prev.get("end_space") \
                        and re.match(r"^[A-Za-z0-9%._~:/?#\[\]@!$&'()*+,;=-]+", c):
                    merged = a + c
                    if not _joins_without_space(a):
                        D.break_decisions[(prev["page"] - 1, "cjk", *_edge_tokens(a, c))] = ""
                elif _hyphen_candidate(a, c) and D.hyphen_break(prev["page"] - 1, a, c, res.warnings):
                    merged = a[:-1] + c
                elif prev.get("end_full") and _CJK_END.search(a) and _CJK_START.match(c):
                    if D.wrap_kept or prev.get("end_space"):
                        sep = "" if (D.wrap_kept and not prev.get("end_space")) else " "
                    else:
                        sep = D.cjk_break(prev["page"] - 1, a, c, res.warnings)
                    merged = a + sep + c
                else:
                    merged = a + _wrap_sep(a, c, False) + c
            if merged is not None:
                prev["text"] = merged
                prev.update(y1=b.get("y1", prev.get("y1")), end_full=b.get("end_full"), end_page=b["page"],
                            end_space=b.get("end_space"))
                continue
        out.append(b)
    # cover page: a sparse page 1 holding a title size used nowhere else
    for b in out:
        b["cover"] = D.has_cover and b.get("page") == 1
    return out


def _render(blocks, D: _Doc, opts: Options, res: Result) -> str:
    parts: list[str] = []
    page_parts: dict[int, int] = {}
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
        part_index = len(parts)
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
                if b.get("cover"):
                    while i + 1 < len(blocks) and blocks[i + 1]["kind"] == "heading" \
                            and blocks[i + 1]["level"] == b["level"]:
                        i += 1
                        text += "<br>" + blocks[i]["text"]
                else:
                    # wrapped multi-line heading / title on a non-cover page
                    cur = b
                    pw = D.doc[b["page"] - 1].rect.width
                    while i + 1 < len(blocks):
                        nxt = blocks[i + 1]
                        if nxt["kind"] != "heading" or nxt["level"] != b["level"] \
                                or nxt["page"] != b["page"] or nxt.get("callout") != b.get("callout") \
                                or _NEW_SECTION_RE.match(nxt["text"]):
                            break
                        lh = max(cur["y1"] - cur["y"], D.body_size)
                        if not (-2 <= nxt["y"] - cur["y1"] < 1.2 * lh):
                            break
                        mid_a = (cur["x"] + cur["x1"]) / 2
                        mid_b = (nxt["x"] + nxt["x1"]) / 2
                        both_centered = abs(mid_a - mid_b) <= 5 and abs(mid_a - pw / 2) <= 20
                        same_left = abs(nxt["x"] - cur["x"]) <= 3 and cur.get("end_full")
                        if not (both_centered or same_left):
                            break
                        i += 1
                        text = f"{text} {nxt['text']}".strip()
                        cur = nxt
                line = "#" * b["level"] + " " + text
                if b.get("callout"):
                    line = "> " + line
                parts.append(line)
                if b.get("cover") and b["level"] == 1:
                    parts.append("---")
        elif k in ("para", "margin"):
            parts.append(b["text"])
        elif k == "callout":
            body = "> " + b["text"].replace("\n", "\n> ")
            if parts and parts[-1].startswith("> ") and i > 0 and blocks[i - 1]["kind"] == "callout" \
                    and blocks[i - 1].get("box") == b.get("box"):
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
            alt = re.sub(r"(?<!\\)([\[\]])", r"\\\1", alt)
            name = f"figure_{b['n']}_p{b['page']:02d}.{b['ext']}"
            if opts.embed_images:
                mime = "jpeg" if b["ext"] in ("jpg", "jpeg") else b["ext"]
                src = f"data:image/{mime};base64," + base64.b64encode(b["data"]).decode()
            else:
                src = f"{opts.asset_dir}/{name}"
                res.assets[src] = b["data"]
            parts.append(f"![{alt}]({src})")
        # A blank page or one wholly absorbed into a preceding block has no start of its own.
        if k != "marker" and len(parts) > part_index:
            page_parts.setdefault(b["page"], part_index)
        i += 1
    if in_center:
        parts.append("</div>")

    part_pages = {index: page for page, index in page_parts.items()}
    text = []
    line = 0
    for index, part in enumerate(parts):
        part = re.sub(r"\n{3,}", "\n\n", part.strip("\n"))
        if not part:
            continue
        if not text:
            part = part.lstrip()
        if index in part_pages:
            res.page_starts[part_pages[index]] = line
        text.append(part)
        line += part.count("\n") + 2
    return "\n\n".join(text).rstrip() + "\n"


# --------------------------------------------------------------------------- verification

def _tokens(text: str) -> collections.Counter:
    return collections.Counter(t.lower() for t in re.findall(r"[^\W_]+", text))


def verify(pdf_bytes: bytes, markdown: str, D: _Doc | None = None, omitted=()) -> dict:
    """Compare the words of the PDF body text with the words of the Markdown.

    ``omitted`` is text the converter dropped on purpose (repeated table headers);
    it is counted separately instead of being reported as missing."""
    if D is None:
        D = _Doc(pymupdf.open(stream=pdf_bytes, filetype="pdf"), Options())
    # Reconstruct only physically plausible wraps in the source. Margin text is inventoried
    # on its own so it cannot interrupt body text spanning a page break.
    def append(stream, line, pno, bno, t):
        """Append a line to a text stream, joined to the stream's previous line the way the
        converter joins wrapped lines."""
        buf, state = stream
        prev, prev_pno, prev_bno = state
        if prev is not None:
            previous_text = _line_text(prev)
            mid_prev = (prev["bbox"][0] + prev["bbox"][2]) / 2
            mid_line = (line["bbox"][0] + line["bbox"][2]) / 2
            centered = prev_pno == pno and abs(mid_prev - mid_line) <= 3 \
                and abs(mid_prev - D.doc[pno].rect.width / 2) <= 15 \
                and line["bbox"][0] > prev["bbox"][0] + 3 and line["bbox"][2] < prev["bbox"][2] - 3
            same_block_first_indent = prev_pno == pno and prev_bno == bno \
                and 3 < prev["bbox"][0] - line["bbox"][0] < 40
            hanging = prev_pno == pno and 4 < line["bbox"][0] - prev["bbox"][0] < 40 \
                and bool(re.match(rf"^\s*(?:\[\d+\]|\d+\.|[{BULLETS}-])\s*", previous_text)) \
                and not _ITEM_RE.match(t)
            aligned = abs(prev["bbox"][0] - line["bbox"][0]) <= 3 or centered \
                or same_block_first_indent or hanging
            vgap = line["bbox"][1] - prev["bbox"][3]
            close = prev_pno == pno and (
                (-2 <= vgap < D.body_size) or (
                    line["bbox"][1] > prev["bbox"][1] + 0.3 * D.body_size
                    and -0.5 * D.body_size <= vgap < D.body_size))
            continuation = aligned and (close or prev_pno == pno - 1) \
                and not _REF_ITEM_RE.match(t) \
                and not (_ITEM_RE.match(t) and not D._is_full(prev_pno, prev)) \
                and not re.search(r"[.!?。！？]\s*$", previous_text) \
                and (close or _CJK_START.match(t.lstrip()) or t.lstrip()[:1].islower())
            key = (prev_pno, "cjk", *_edge_tokens(previous_text, t))
            if continuation and _hyphen_candidate(previous_text, t) \
                    and D.hyphen_break(prev_pno, previous_text, t):
                buf[-1] = buf[-1].rstrip()[:-1]
            elif continuation and key in D.break_decisions and previous_text == previous_text.rstrip():
                buf.append(D.break_decisions[key])
            elif continuation:
                buf.append(D.wrap_separator(prev_pno, None)(prev, t))
            else:
                buf.append(" ")
        buf.append(t)
        state[:] = [line, pno, bno]

    body = ([], [None, None, None])
    margin = ([], [None, None, None])
    for pno, (page, d) in enumerate(zip(D.doc, D.pages)):
        for bno, b in enumerate(d["blocks"]):
            if b["type"]:
                continue
            for l in b["lines"]:
                t = _line_text(l)
                if not t.strip() or D.is_running(page, l):
                    continue
                prev, prev_pno, _ = body[1]
                # Bottom-margin text (specimen labels, notes) is inventoried in its own stream
                # so it cannot interrupt body text running over a page break, unless it directly
                # continues the body line above it (dense pages run into this zone).
                in_margin = l["bbox"][1] > page.rect.height * 0.92 and not (
                    prev is not None and prev_pno == pno and abs(prev["bbox"][0] - l["bbox"][0]) <= 3
                    and -2 <= l["bbox"][1] - prev["bbox"][3] < D.body_size and D._is_full(pno, prev))
                append(margin if in_margin else body, l, pno, bno, t)
    text, margins = body[0], margin[0]
    # "*" is dropped on both sides: bold/italic markers may sit inside a word ("**ab**c").
    a = _tokens(("".join(text) + " " + "".join(margins)).replace("*", "").replace("\u00ad", ""))
    # Code blocks hold their text literally: tags and backslashes in them are content. Markup
    # is removed only outside the fences.
    parts = re.split(r"(^```[^\n]*\n.*?^```$)", markdown, flags=re.S | re.M)
    cleaned = []
    for i, part in enumerate(parts):
        if i % 2:
            cleaned.append(re.sub(r"^```[^\n]*\n|^```$", " ", part, flags=re.M))
            continue
        md = re.sub(r"<!--.*?-->", " ", part)
        md = re.sub(r"!\[(?:\\.|[^\]\\])*\]\([^)]*\)", " ", md)
        md = re.sub(r"(?<!\\)</?[A-Za-z][^>\n]*>", " ", md)
        cleaned.append(re.sub(r"\\([\\*<>\[\]&\x60|])", r"\1", md))
    md = "".join(cleaned)
    b = _tokens(md.replace("*", ""))
    om = _tokens(" ".join(omitted))
    hid = _tokens(" ".join(D.hidden_text))
    missing, extra = a - (b + om), b - a
    return {
        "omitted_words": sum(om.values()),
        "hidden_words": sum(hid.values()),
        "hidden_pages": len(D.hidden_pages),
        "pdf_words": sum(a.values()),
        "md_words": sum(b.values()),
        "missing": dict(missing.most_common(50)),
        "extra": dict(extra.most_common(50)),
        "text_complete": not missing,
    }


def convert_file(path: str, options: Options | None = None) -> Result:
    with open(path, "rb") as f:
        return convert(f.read(), options)
