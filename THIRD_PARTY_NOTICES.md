# Third-party software

This project is licensed under the GNU Affero General Public License v3.0 or later
(see [LICENSE](LICENSE)). It uses the following third-party components. The software is not
copied into this repository: the web app loads it at run time from public CDNs / PyPI. The only
third-party material in the repository is a subset of the Noto Sans KR font embedded in the
sample PDF.

| Component | Used for | License |
|---|---|---|
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) / [MuPDF](https://mupdf.com/) (Artifex Software) | PDF parsing in the converter, CLI and web app | GNU AGPL-3.0, or Artifex commercial license |
| [Pyodide](https://github.com/pyodide/pyodide) | Python runtime in the browser | MPL-2.0 (bundled CPython: PSF License) |
| [marked](https://github.com/markedjs/marked) | Markdown preview in the web app | MIT |
| [DOMPurify](https://github.com/cure53/DOMPurify) | Sanitising the preview HTML | Apache-2.0 or MPL-2.0 |
| [Noto Sans KR](https://fonts.google.com/noto/specimen/Noto+Sans+KR) (Google) | A subset is embedded in the sample PDF (`web/sample.pdf`) for its Korean page | SIL Open Font License 1.1 |

## Why AGPL

PyMuPDF is available under the AGPL-3.0 or a commercial license from Artifex. This project uses
it under the AGPL, so the project itself is released under the AGPL. If you redistribute it or
run a modified version as a network service, you must make your source code available under the
same license (AGPL §13). The web app links to its source in the page footer for this reason.

To use this code in a closed-source product, you need a commercial PyMuPDF license from Artifex
and permission from the copyright holders of this project.
