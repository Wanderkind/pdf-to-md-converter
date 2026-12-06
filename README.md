# PDF → Markdown converter

Layout-preserving conversion of report-style PDFs into Markdown. It keeps every word of the body text,
rebuilds the visual structure and checks the result against the PDF.

**Web app:** https://wanderkind.github.io/pdf-to-md-converter/ runs entirely in the browser.
Python and PyMuPDF are compiled to WebAssembly (Pyodide), so PDFs are never uploaded anywhere.
Each result can be compared with the original: the **Original PDF** and **Side by side** tabs show
the PDF's pages (rendered in the browser) next to the Markdown preview. A sample PDF is built in.
The interface is available in English and Korean (한국어), with Light / Dark / System colour
themes in the Appearance panel.

## What it does automatically

| PDF layout | Markdown output |
|---|---|
| Font-size hierarchy | `#` … `######` headings, ranked from the sizes used in the document |
| Cover page | Centred block, title lines merged into one `#` heading, small labels in bold |
| Ruled / shaded tables | Pipe tables, rebuilt cell by cell from word positions (wrapped cells, split header cells, bold cells) |
| Header-less key/value tables | Table with an empty header row |
| Table continued on the next page | One table when the repeated headers and column boundaries agree |
| Shaded call-out boxes | Block quotes with the title on its own line |
| Bullets, numbered lists | `-` and `1.` lists |
| Two-column lists (e.g. contents) | Header-less table |
| Pseudo-code / schema blocks | Fenced code blocks with indentation and blank lines kept |
| Paragraphs broken by page or column breaks; wrapped reference entries | Joined back into one paragraph |
| Documents that store every line separately (common in Korean word-processor exports) | Lines re-joined into paragraphs |
| Korean / CJK text wrapped inside a word | Rejoined using visual line positions and retained spaces, including mixed-script identifiers |
| Line breaks the layout cannot decide (no retained spaces, a short line in a table cell, a printed line-end hyphen) | Decided from the document's own vocabulary: if the same word is printed elsewhere in the PDF on a single line, only joined (or only separated / only hyphenated), that form is used. Otherwise the printed form is kept and a warning names the page and the break |
| Enumerated lines (①, 1., 가., bullets) inside one text block | Kept on their own lines |
| Headings in a larger but non-bold font; drop-shadow duplicates | Headings; the shadow copy is dropped |
| Wingdings / Symbol font characters | The Unicode symbols they depict (★, ✓, α, →, …) |
| Running headers, footers, page numbers | Removed (detected as text repeated on most pages) |
| Images | Extracted to `<name>_assets/` or embedded as base64; the caption becomes the alt text |
| Page breaks | Hidden `<!-- Page N -->` comments (optional) |

Every conversion ends with a **text check**: the words of the PDF body are compared with the words
of the Markdown, and anything missing is reported. Repeated table headers that were merged on purpose
are counted separately.

## Known limits

- Figures that are raster images are not transcribed into text. Add a description by hand if
  readers (or AI tools) need the content of a diagram.
- Two clearly separated text columns are read in column order. More complex layouts, footnotes and equations may need review.
- Some PDFs discard the evidence that tells a word boundary from a mid-word wrap: no trailing
  spaces, or an ordinary hyphen used both inside words and as a typesetting break. The
  converter then looks for the same word printed elsewhere in the document. When the document
  never prints it (or prints both forms), it keeps the printed form (a space, or the hyphen),
  counts the case in `stats["line_breaks"]` and adds a warning with the page and the break. An
  explicit soft hyphen (U+00AD) is always removed. There is no built-in dictionary.
- Scanned PDFs without a text layer need OCR first.
- The layout rules are heuristics tuned on report-style documents. Check unusual layouts.

## Command line

```bash
pip install -r requirements.txt
python -m pdf2md report.pdf                    # writes report.md (+ report_assets/)
python -m pdf2md report.pdf --embed-images     # single self-contained .md
python -m pdf2md a.pdf b.pdf --no-page-markers
```

Options: `-o/--output`, `--embed-images`, `--asset-dir`, `--no-page-markers`,
`--keep-split-tables`, `--keep-running-text`. The exit code is 1 if the text check finds missing words.

As a library:

```python
from pdf2md import Options, convert
res = convert(open("report.pdf", "rb").read(), Options(embed_images=True))
res.markdown, res.assets, res.stats["text_complete"]
```

## Layout of the repository

```
pdf2md/converter.py   the converter (PyMuPDF + standard library only; also runs in Pyodide)
pdf2md/__main__.py    command-line interface
web/                  static web app (index.html, app.js, worker.js, style.css, sample.pdf)
tests/                unit tests on a generated sample PDF (tests/sample_pdf.py)
scripts/build_site.py assembles web/ + converter.py into _site/
```

Run the tests and preview the site locally:

```bash
python -m unittest discover -s tests
python scripts/build_site.py && python -m http.server -d _site 8000
```

Pushes to `main` run the tests and deploy `_site/` to GitHub Pages
(`.github/workflows/pages.yml`).

The browser build pins Pyodide 0.29.0 and the PyMuPDF 1.28.2 WebAssembly wheel from PyPI
(`web/worker.js`). The converter runs in a Web Worker because PyMuPDF's WebAssembly module is
too large to compile on the main thread.

## License

[GNU AGPL-3.0-or-later](LICENSE). The converter is built on
[PyMuPDF](https://github.com/pymupdf/PyMuPDF), which is licensed under the AGPL-3.0 (or a commercial
license from Artifex), so this project uses the same license. If you redistribute it or run a
modified version as a network service, you must publish your source under the AGPL too. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for the licenses of the libraries the web app loads.
