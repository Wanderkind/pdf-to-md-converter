// SPDX-License-Identifier: AGPL-3.0-or-later
"use strict";

const worker = new Worker("worker.js");
const pending = new Map();
let nextId = 1;

const $ = (sel) => document.querySelector(sel);
const engine = $("#engine");
const engineText = $("#engine-text");

const { t, set: setText } = window.i18n;

function setEngine(state, key, vars) {
  engine.className = "engine " + state;
  setText(engineText, key, vars);
}

worker.onmessage = (e) => {
  const m = e.data;
  if (m.type === "status") setEngine("loading", m.key);
  else if (m.type === "ready") {
    setEngine("ready", "engine_ready");
    if (m.versions) {
      window.pdf2mdEngine = m.versions;          // for diagnostics: the versions actually loaded
      engine.title = `Pyodide ${m.versions.pyodide} · PyMuPDF ${m.versions.pymupdf} (MuPDF ${m.versions.mupdf})`;
    }
  }
  else if (m.type === "result" || m.type === "error") {
    if (m.type === "error" && m.id === undefined) setEngine("error", "engine_failed", { msg: m.message });
    const p = pending.get(m.id);
    if (!p) return;
    pending.delete(m.id);
    m.type === "result" ? p.resolve(m.result) : p.reject(new Error(m.message));
  }
};
worker.onerror = (e) => setEngine("error", "engine_failed", { msg: e.message || "unknown error" });
worker.postMessage({ type: "init" });

function options() {
  const imgMode = document.querySelector('input[name="images"]:checked').value;
  return {
    embed_images: imgMode === "embed",
    remove_images: imgMode === "none",
    page_markers: $("#opt-markers").checked,
    merge_split_tables: $("#opt-merge").checked,
    drop_running_text: $("#opt-running").checked,
  };
}

function convertBytes(bytes, name) {
  const id = nextId++;
  const stem = name.replace(/\.pdf$/i, "");
  const opts = { ...options(), asset_dir: stem + "_assets" };
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    worker.postMessage({ type: "convert", id, bytes, options: opts, mdName: stem + ".md" });
  });
}

function download(data, filename, mime) {
  const url = URL.createObjectURL(new Blob([data], { type: mime }));
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function b64ToBytes(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function renderPreview(md, assets, pageStarts) {
  if (!window.marked || !window.DOMPurify) return null;
  // separate image files are shown inline in the preview only
  let text = md;
  if (pageStarts) {
    const lines = text.split("\n");
    for (const [page, line] of Object.entries(pageStarts)) {
      lines[line] = `<div data-pdf-page="${page}"></div>\n\n` + lines[line];
    }
    text = lines.join("\n");
  }
  for (const [path, b64] of Object.entries(assets || {})) {
    const ext = path.split(".").pop().toLowerCase();
    const mime = ext === "jpg" || ext === "jpeg" ? "image/jpeg" : "image/" + ext;
    text = text.split("](" + path + ")").join("](data:" + mime + ";base64," + b64 + ")");
  }
  text = text.replace(/<!--[\s\S]*?-->/g, "");
  return DOMPurify.sanitize(marked.parse(text, { gfm: true }));
}

function renderPages(bytes) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    worker.postMessage({ type: "render", id, bytes, width: 900 });
  });
}

// The original PDF, rendered page by page to images by the same engine (works in every browser).
function pdfPages(pages, name, url) {
  const wrap = document.createElement("div");
  wrap.className = "pdf-pages";
  pages.forEach(({ png, width, height }, i) => {
    const img = Object.assign(document.createElement("img"), {
      src: "data:image/png;base64," + png, width, height, loading: "lazy",
    });
    img.dataset.i18nAlt = "page_alt";
    img.dataset.i18nVars = JSON.stringify({ name, n: i + 1 });
    img.alt = t("page_alt", { name, n: i + 1 });
    const label = Object.assign(document.createElement("div"), { className: "page-label" });
    setText(label, "page_n", { n: i + 1 });
    wrap.append(label, img);
  });
  const note = document.createElement("p");
  note.className = "pdf-note";
  const link = Object.assign(document.createElement("a"), { href: url, target: "_blank", rel: "noopener" });
  setText(link, "open_pdf");
  note.append(link);
  return [note, wrap];
}

function syncSplitScroll(pdf, markdown) {
  const labels = pdf.querySelectorAll(".page-label");
  const scrollTops = new WeakMap([[pdf, pdf.scrollTop], [markdown, markdown.scrollTop]]);

  // Interpolate between matching page starts and keep both ends reachable.
  function scrollPosition(pane) {
    return {
      limit: pane.scrollHeight - pane.clientHeight,
      top: pane.scrollTop,
      viewportTop: pane.getBoundingClientRect().top + pane.clientTop,
    };
  }

  function follow(source, target) {
    const from = scrollPosition(source);
    if (scrollTops.get(source) === from.top) return;
    scrollTops.set(source, from.top);
    const to = scrollPosition(target);
    const anchors = markdown.querySelectorAll("[data-pdf-page]");
    if (from.limit <= 0 || to.limit <= 0 || !anchors.length) return;

    let start = 0;
    let targetStart = 0;
    let end = from.limit;
    let targetEnd = to.limit;
    for (const anchor of anchors) {
      const label = labels[Number(anchor.dataset.pdfPage) - 1];
      if (!label) continue;
      const [fromAnchor, toAnchor] = source === pdf ? [label, anchor] : [anchor, label];
      const next = fromAnchor.getBoundingClientRect().top - from.viewportTop + from.top;
      const targetNext = toAnchor.getBoundingClientRect().top - to.viewportTop + to.top;
      if (next <= start || targetNext <= targetStart || next >= from.limit || targetNext >= to.limit) continue;
      if (from.top <= next) {
        end = next;
        targetEnd = targetNext;
        break;
      }
      start = next;
      targetStart = targetNext;
    }
    const progress = Math.min(1, Math.max(0, (from.top - start) / (end - start)));
    target.scrollTop = targetStart + progress * (targetEnd - targetStart);
    // Ignore the event from this write, while allowing a user to switch panes immediately.
    scrollTops.set(target, target.scrollTop);
  }

  pdf.addEventListener("scroll", () => follow(pdf, markdown));
  markdown.addEventListener("scroll", () => follow(markdown, pdf));
}

function addCard(name, bytes) {
  const node = $("#card-tpl").content.firstElementChild.cloneNode(true);
  node.querySelector(".name").textContent = name;
  setText(node.querySelector(".badge"), "badge_busy");
  node.querySelector(".badge").className = "badge busy";
  window.i18n.apply(node);
  $("#results").prepend(node);
  let pages = null;
  const views = ["preview", "original", "split", "source"];
  for (const tab of node.querySelectorAll(".tab")) {
    tab.addEventListener("click", async () => {
      const view = tab.dataset.view;
      node.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t === tab));
      for (const v of views) node.querySelector("." + v).hidden = v !== view;
      if (view !== "original" && view !== "split") return;
      const target = node.querySelector(view === "original" ? ".original" : ".split-pdf");
      if (target.dataset.filled) return;
      target.dataset.filled = "1";
      setText(target, "rendering");
      try {
        pages = pages || renderPages(bytes);
        const url = URL.createObjectURL(new Blob([bytes], { type: "application/pdf" }));
        const [note, wrap] = pdfPages(await pages, name, url);
        target.replaceChildren(note, wrap);
        delete target.dataset.i18n;
        if (view === "split") syncSplitScroll(wrap, node.querySelector(".split-md"));
      } catch (err) {
        setText(target, "render_failed", { msg: err.message });
        delete target.dataset.filled;
        pages = null;
      }
    });
  }
  return node;
}

function fillCard(node, name, r) {
  const stem = name.replace(/\.pdf$/i, "");
  const s = r.stats;
  const badge = node.querySelector(".badge");
  setText(badge, s.text_complete ? "badge_done" : "badge_check");
  badge.className = "badge " + (s.text_complete ? "ok" : "warn");
  if (s.removed_images) {
    setText(node.querySelector(".stats"), "stats_no_images",
      { pages: s.pages, tables: s.tables, removed: s.removed_images, words: s.md_words });
  } else {
    setText(node.querySelector(".stats"), "stats",
      { pages: s.pages, tables: s.tables, images: s.images, words: s.md_words });
  }
  const check = node.querySelector(".check");
  if (s.text_complete) {
    setText(check, s.omitted_words ? "check_ok_merged" : "check_ok", { n: s.pdf_words, m: s.omitted_words });
    check.className = "check ok";
  } else {
    const miss = Object.entries(s.missing).map(([w, n]) => (n > 1 ? `${w} ×${n}` : w)).join(", ");
    setText(check, "check_missing", { list: miss });
    check.className = "check warn";
  }
  // Hidden text skipped, line breaks the layout could not decide, and the converter's warnings
  const warn = node.querySelector(".warnings");
  warn.replaceChildren();
  if (s.hidden_words) {
    const p = document.createElement("p");
    setText(p, "hidden_summary", { words: s.hidden_words, pages: s.hidden_pages });
    warn.append(p);
  }
  const lb = s.line_breaks || {};
  const joined = (lb.joined_by_document_vocabulary || 0) + (lb.hyphen_removed_by_document_vocabulary || 0);
  const apart = (lb.space_kept_by_document_vocabulary || 0) + (lb.hyphen_kept_by_document_vocabulary || 0);
  const undecided = (lb.ambiguous_cjk_break_space_kept || 0) + (lb.ambiguous_hyphen_kept || 0);
  if (joined + apart + undecided) {
    const p = document.createElement("p");
    setText(p, "breaks_summary", { joined, apart, undecided });
    warn.append(p);
  }
  if (r.warnings.length) {
    const title = document.createElement("p");
    setText(title, "warnings_title", { n: r.warnings.length });
    const list = document.createElement("ul");
    for (const w of r.warnings) list.append(Object.assign(document.createElement("li"), { textContent: w }));
    warn.append(title, list);
  }

  node.querySelector(".dl-md").onclick = () => download(r.markdown, stem + ".md", "text/markdown;charset=utf-8");
  const zipBtn = node.querySelector(".dl-zip");
  if (r.zip) {
    zipBtn.hidden = false;
    zipBtn.onclick = () => download(b64ToBytes(r.zip), stem + ".zip", "application/zip");
  }
  node.querySelector(".copy").onclick = async (ev) => {
    await navigator.clipboard.writeText(r.markdown);
    setText(ev.target, "copied");
    setTimeout(() => setText(ev.target, "copy"), 1500);
  };
  node.querySelector(".source").textContent = r.markdown;
  const html = renderPreview(r.markdown, r.assets);
  const preview = node.querySelector(".preview");
  const splitMd = node.querySelector(".split-md");
  if (html === null) {
    setText(preview, "preview_unavailable");
    setText(splitMd, "preview_unavailable");
  } else {
    preview.innerHTML = html;
    const renderSplit = () => {
      splitMd.innerHTML = renderPreview(r.markdown, r.assets, r.page_starts);
    };
    if (node.querySelector(".split").hidden) {
      node.querySelector('[data-view="split"]').addEventListener("click", renderSplit, { once: true });
    } else {
      renderSplit();
    }
  }
}

async function handle(name, bytes) {
  const node = addCard(name, bytes);
  try {
    const r = await convertBytes(bytes, name);
    fillCard(node, name, r);
  } catch (err) {
    const badge = node.querySelector(".badge");
    setText(badge, "badge_failed");
    badge.className = "badge err";
    setText(node.querySelector(".check"), "conv_failed", { msg: err.message });
    node.querySelector(".check").className = "check warn";
  }
}

async function handleFiles(files) {
  for (const f of files) {
    if (!/\.pdf$/i.test(f.name) && f.type !== "application/pdf") continue;
    await handle(f.name, new Uint8Array(await f.arrayBuffer()));
  }
}

const drop = $("#drop");
$("#file").addEventListener("change", (e) => {
  handleFiles([...e.target.files]);
  e.target.value = "";
});
["dragenter", "dragover"].forEach((t) =>
  drop.addEventListener(t, (e) => {
    e.preventDefault();
    drop.classList.add("over");
  })
);
["dragleave", "drop"].forEach((t) =>
  drop.addEventListener(t, (e) => {
    e.preventDefault();
    drop.classList.remove("over");
  })
);
drop.addEventListener("drop", (e) => handleFiles([...e.dataTransfer.files]));
$("#sample").addEventListener("click", async () => {
  const res = await fetch("sample.pdf");
  handle("sample.pdf", new Uint8Array(await res.arrayBuffer()));
});

// Appearance panel: open beside the content on wide screens, collapsed on narrow ones.
const appearance = $("#appearance");
const narrow = window.matchMedia("(max-width: 1000px)");
const syncAppearance = () => (appearance.open = !narrow.matches);
syncAppearance();
if (narrow.addEventListener) narrow.addEventListener("change", syncAppearance);
