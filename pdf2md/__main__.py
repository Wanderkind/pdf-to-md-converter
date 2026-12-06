# SPDX-License-Identifier: AGPL-3.0-or-later
"""Command-line interface: python -m pdf2md input.pdf [-o output.md] [--embed-images]"""
import argparse
import os
import sys

from .converter import Options, convert_file


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="pdf2md", description="Convert PDFs to layout-preserving Markdown.")
    p.add_argument("pdf", nargs="+", help="input PDF file(s)")
    p.add_argument("-o", "--output", help="output .md path (single input only); default: next to the PDF")
    img = p.add_mutually_exclusive_group()
    img.add_argument("--embed-images", action="store_true", help="embed images as base64 data URIs")
    img.add_argument("--no-images", action="store_true", help="omit all images from the output")
    p.add_argument("--asset-dir", help="image folder name (default: <name>_assets)")
    p.add_argument("--no-page-markers", action="store_true", help="omit <!-- Page N --> comments")
    p.add_argument("--keep-split-tables", action="store_true", help="do not merge tables continued across pages")
    p.add_argument("--keep-running-text", action="store_true", help="keep running headers/footers")
    a = p.parse_args(argv)
    if a.output and len(a.pdf) > 1:
        p.error("-o can only be used with a single input file")

    status = 0
    for pdf in a.pdf:
        out = a.output or os.path.splitext(pdf)[0] + ".md"
        stem = os.path.splitext(os.path.basename(out))[0]
        opts = Options(
            embed_images=a.embed_images,
            remove_images=a.no_images,
            asset_dir=a.asset_dir or f"{stem}_assets",
            page_markers=not a.no_page_markers,
            merge_split_tables=not a.keep_split_tables,
            drop_running_text=not a.keep_running_text,
        )
        res = convert_file(pdf, opts)
        base = os.path.dirname(os.path.abspath(out))
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(res.markdown)
        for rel, data in res.assets.items():
            path = os.path.join(base, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        s = res.stats
        check = "complete" if s["text_complete"] else f"MISSING {sum(s['missing'].values())} words: {list(s['missing'])[:10]}"
        imgs = f"{s['removed_images']}(removed)" if s.get("removed_images") else str(s["images"])
        print(f"{pdf} -> {out}  pages={s['pages']} tables={s['tables']} images={imgs} "
              f"words pdf={s['pdf_words']} md={s['md_words']} text {check}")
        if s.get("hidden_words"):
            print(f"  hidden text skipped: {s['hidden_words']} words covered by opaque shapes "
                  f"on {s['hidden_pages']} pages", file=sys.stderr)
        for w in res.warnings:
            print("  warning:", w, file=sys.stderr)
        if not s["text_complete"]:
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
