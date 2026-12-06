# SPDX-License-Identifier: AGPL-3.0-or-later
"""Assemble the static web app into _site/ (web/ files + the Python converter it runs).

    python scripts/build_site.py            # build
    python -m http.server -d _site 8000     # preview at http://localhost:8000
"""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))


def main(out: str = os.path.join(ROOT, "_site")) -> None:
    if os.path.isdir(out):
        shutil.rmtree(out)
    shutil.copytree(os.path.join(ROOT, "web"), out)
    os.makedirs(os.path.join(out, "pdf2md"))
    shutil.copy(os.path.join(ROOT, "pdf2md", "converter.py"), os.path.join(out, "pdf2md", "converter.py"))
    if not os.path.exists(os.path.join(out, "sample.pdf")):
        from showcase_pdf import build
        with open(os.path.join(out, "sample.pdf"), "wb") as f:
            f.write(build())
    open(os.path.join(out, ".nojekyll"), "w").close()
    print("built", out)


if __name__ == "__main__":
    main(*sys.argv[1:])
