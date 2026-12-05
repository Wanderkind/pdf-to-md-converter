// SPDX-License-Identifier: AGPL-3.0-or-later
"use strict";

const worker = new Worker("worker.js");
const pending = new Map();
let nextId = 1;

const $ = (sel) => document.querySelector(sel);
const engine = $("#engine");
const engineText = $("#engine-text");

function setEngine(state, text) {
  engine.className = "engine " + state;
  engineText.textContent = text;
}

worker.onmessage = (e) => {
  const m = e.data;
  if (m.type === "status") setEngine("loading", m.text);
  else if (m.type === "ready") setEngine("ready", "Converter ready");
  else if (m.type === "result" || m.type === "error") {
    if (m.type === "error" && m.id === undefined) setEngine("error", "Could not start the converter: " + m.message);
    const p = pending.get(m.id);
    if (!p) return;
    pending.delete(m.id);
    m.type === "result" ? p.resolve(m.result) : p.reject(new Error(m.message));
  }
};
worker.onerror = (e) => setEngine("error", "Converter failed to load: " + (e.message || "unknown error"));
worker.postMessage({ type: "init" });

function options() {
  return {
    embed_images: document.querySelector('input[name="images"]:checked').value === "embed",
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

function renderPreview(md, assets) {
  // separate image files are shown inline in the preview only
  let text = md;
  for (const [path, b64] of Object.entries(assets || {})) {
    const ext = path.split(".").pop().toLowerCase();
    const mime = ext === "jpg" || ext === "jpeg" ? "image/jpeg" : "image/" + ext;
    text = text.split("](" + path + ")").join("](data:" + mime + ";base64," + b64 + ")");
  }
  text = text.replace(/<!--[\s\S]*?-->/g, "");
  if (!window.marked || !window.DOMPurify) return null;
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
  pages.forEach((b64, i) => {
    const img = Object.assign(document.createElement("img"), {
      src: "data:image/png;base64," + b64, alt: `${name}, page ${i + 1}`, loading: "lazy",
    });
    const label = Object.assign(document.createElement("div"), { className: "page-label", textContent: `Page ${i + 1}` });
    wrap.append(label, img);
  });
  const note = document.createElement("p");
  note.className = "pdf-note";
  note.append(Object.assign(document.createElement("a"), {
    href: url, target: "_blank", rel: "noopener", textContent: "Open the original PDF in a new tab",
  }));
  return [note, wrap];
}

function addCard(name, bytes) {
  const node = $("#card-tpl").content.firstElementChild.cloneNode(true);
  node.querySelector(".name").textContent = name;
  node.querySelector(".badge").textContent = "Converting…";
  node.querySelector(".badge").className = "badge busy";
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
      target.textContent = "Rendering pages…";
      try {
        pages = pages || renderPages(bytes);
        const url = URL.createObjectURL(new Blob([bytes], { type: "application/pdf" }));
        target.replaceChildren(...pdfPages(await pages, name, url));
      } catch (err) {
        target.textContent = "Could not render the PDF: " + err.message;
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
  badge.textContent = s.text_complete ? "Done" : "Check text";
  badge.className = "badge " + (s.text_complete ? "ok" : "warn");
  node.querySelector(".stats").textContent =
    `${s.pages} pages · ${s.tables} tables · ${s.images} images · ${s.md_words.toLocaleString()} words`;
  const check = node.querySelector(".check");
  if (s.text_complete) {
    check.textContent = `Text check passed: all ${s.pdf_words.toLocaleString()} words of the PDF body are in the Markdown` +
      (s.omitted_words ? ` (${s.omitted_words} words of repeated table headers merged).` : ".");
    check.className = "check ok";
  } else {
    const miss = Object.entries(s.missing).map(([w, n]) => (n > 1 ? `${w} ×${n}` : w)).join(", ");
    check.textContent = "Some words were not found in the Markdown: " + miss;
    check.className = "check warn";
  }
  if (r.warnings.length) check.textContent += " Warnings: " + r.warnings.join("; ");

  node.querySelector(".dl-md").onclick = () => download(r.markdown, stem + ".md", "text/markdown;charset=utf-8");
  const zipBtn = node.querySelector(".dl-zip");
  if (r.zip) {
    zipBtn.hidden = false;
    zipBtn.onclick = () => download(b64ToBytes(r.zip), stem + ".zip", "application/zip");
  }
  node.querySelector(".copy").onclick = async (ev) => {
    await navigator.clipboard.writeText(r.markdown);
    ev.target.textContent = "Copied";
    setTimeout(() => (ev.target.textContent = "Copy Markdown"), 1500);
  };
  node.querySelector(".source").textContent = r.markdown;
  const html = renderPreview(r.markdown, r.assets);
  const preview = node.querySelector(".preview");
  const splitMd = node.querySelector(".split-md");
  if (html === null) {
    preview.textContent = "Preview unavailable (renderer did not load). Use the Markdown tab.";
    splitMd.textContent = preview.textContent;
  } else {
    preview.innerHTML = html;
    splitMd.innerHTML = html;
  }
}

async function handle(name, bytes) {
  const node = addCard(name, bytes);
  try {
    const r = await convertBytes(bytes, name);
    fillCard(node, name, r);
  } catch (err) {
    const badge = node.querySelector(".badge");
    badge.textContent = "Failed";
    badge.className = "badge err";
    node.querySelector(".check").textContent = "Conversion failed: " + err.message;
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
