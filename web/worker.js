// SPDX-License-Identifier: AGPL-3.0-or-later
/* Runs the Python converter (pdf2md/converter.py) on PyMuPDF inside Pyodide.
 * A worker is required: PyMuPDF's WebAssembly module is too large to be
 * compiled synchronously on the main thread. */
const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.29.0/full/";
const PYMUPDF_WHEEL =
  "https://files.pythonhosted.org/packages/58/8c/d897dcd32a25b58186c968b15ce4324ca029e9d96460de12325314e390be/" +
  "pymupdf-1.28.2-cp313-abi3-pyemscripten_2025_0_wasm32.whl";

importScripts(PYODIDE_URL + "pyodide.js");

let pyReady = null;

function status(key) {
  postMessage({ type: "status", key });
}

async function init() {
  status("engine_runtime");
  const py = await loadPyodide({ indexURL: PYODIDE_URL });
  status("engine_pymupdf");
  const [wheel, source] = await Promise.all([
    fetch(PYMUPDF_WHEEL).then((r) => {
      if (!r.ok) throw new Error("Could not download PyMuPDF (" + r.status + ")");
      return r.arrayBuffer();
    }),
    fetch("pdf2md/converter.py", { cache: "no-cache" }).then((r) => {
      if (!r.ok) throw new Error("Could not load converter.py (" + r.status + ")");
      return r.text();
    }),
  ]);
  py.unpackArchive(wheel, "wheel");
  py.FS.mkdirTree("/home/pyodide/pdf2md");
  py.FS.writeFile("/home/pyodide/pdf2md/__init__.py", "");
  py.FS.writeFile("/home/pyodide/pdf2md/converter.py", source);
  status("engine_starting");
  await py.runPythonAsync(`
import sys, base64, json
sys.path.insert(0, "/home/pyodide")
from pdf2md.converter import Options, convert

def run(pdf_js, opts_json, md_name):
    o = json.loads(opts_json)
    res = convert(pdf_js.to_bytes(), Options(**o))
    out = {
        "markdown": res.markdown,
        "page_starts": res.page_starts,
        "stats": res.stats,
        "warnings": res.warnings,
        "assets": {k: base64.b64encode(v).decode() for k, v in res.assets.items()},
        "zip": base64.b64encode(res.to_zip(md_name)).decode() if res.assets else None,
    }
    return json.dumps(out)

import pymupdf

def render_pages(pdf_js, width):
    """Render every page to a PNG (base64) about width CSS pixels wide, for comparison."""
    doc = pymupdf.open(stream=pdf_js.to_bytes(), filetype="pdf")
    pages = []
    for page in doc:
        zoom = min(3.0, max(0.5, width / page.rect.width))
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        pages.append({"png": base64.b64encode(pix.tobytes("png")).decode(),
                      "width": pix.width, "height": pix.height})
    return json.dumps(pages)
`);
  const versions = {
    pyodide: py.version,
    pymupdf: py.runPython("import pymupdf; pymupdf.__version__"),
    mupdf: py.runPython("import pymupdf; pymupdf.mupdf_version"),
  };
  postMessage({ type: "ready", versions });
  return py;
}

self.onmessage = async (e) => {
  const msg = e.data;
  try {
    if (!pyReady) {
      pyReady = init().catch((err) => {
        pyReady = null; // allow a retry
        throw err;
      });
    }
    const py = await pyReady;
    if (msg.type === "init") return;
    if (msg.type === "convert") {
      const run = py.globals.get("run");
      const out = run(msg.bytes, JSON.stringify(msg.options), msg.mdName);
      run.destroy();
      postMessage({ type: "result", id: msg.id, result: JSON.parse(out) });
    } else if (msg.type === "render") {
      const render = py.globals.get("render_pages");
      const out = render(msg.bytes, msg.width);
      render.destroy();
      postMessage({ type: "result", id: msg.id, result: JSON.parse(out) });
    }
  } catch (err) {
    postMessage({ type: "error", id: msg.id, message: String((err && err.message) || err) });
  }
};
