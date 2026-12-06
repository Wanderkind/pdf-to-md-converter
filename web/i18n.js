// SPDX-License-Identifier: AGPL-3.0-or-later
/* Interface language (English / 한국어).
 *
 * Elements declare what they show with data attributes and are re-rendered on every
 * language change, including content added later (result cards):
 *   data-i18n="key"          text content
 *   data-i18n-html="key"     inner HTML (only for strings from this file)
 *   data-i18n-alt="key"      alt attribute
 *   data-i18n-aria="key"     aria-label attribute
 *   data-i18n-vars='{"n":3}' values for {placeholders}; numbers are formatted per language;
 *                            {n|one|other} prints the number with a singular/plural word
 * The choice is stored in localStorage; the default follows the browser's languages. */
(function () {
  "use strict";
  var KEY = "pdf2md-lang";
  var LANGS = ["en", "ko"];

  var STRINGS = {
    en: {
      title: "PDF → Markdown Converter",
      description: "Layout-preserving PDF to Markdown conversion that runs entirely in your browser.",
      heading: "PDF → Markdown",
      lede: "Layout-preserving conversion of report-style PDFs: headings, tables, call-out boxes, lists, code blocks and figures. Every word of the body text is kept, and each result is checked against the PDF.",
      privacy: "Runs entirely in your browser (Python + PyMuPDF compiled to WebAssembly). Your PDFs are never uploaded.",
      language: "Language",
      appearance: "Appearance",
      show: "show",
      hide: "hide",
      color: "Color",
      theme_system: "System",
      theme_light: "Light",
      theme_dark: "Dark",
      engine_preparing: "Preparing converter…",
      engine_runtime: "Loading Python runtime…",
      engine_pymupdf: "Loading PDF engine (PyMuPDF)…",
      engine_starting: "Starting converter…",
      engine_ready: "Converter ready",
      engine_failed: "Could not start the converter: {msg}",
      drop_title: "Drop PDF files here",
      drop_hint: "or click to choose files",
      sample_q: "No PDF at hand?",
      sample_btn: "Try the sample PDF",
      sample_view: "view the original",
      options: "Options",
      images: "Images",
      img_embed: "Embed in the .md file",
      img_embed_hint: "(one self-contained file)",
      img_assets: "Separate image files",
      img_assets_hint: "(.zip with an assets folder)",
      img_none: "Remove all images",
      img_none_hint: "(text only, no image files)",
      opt_markers: "Page markers",
      opt_markers_hint: "(hidden <code>&lt;!-- Page N --&gt;</code> comments)",
      opt_merge: "Merge tables that continue onto the next page",
      opt_running: "Remove running headers, footers and page numbers",
      auto_h: "What gets converted automatically",
      auto_1: "Heading levels from font sizes; a centred cover page with the title on one heading.",
      auto_2: "Tables rebuilt cell by cell, including wrapped cells, header rows, header-less key/value tables and tables that continue across pages.",
      auto_3: "Shaded call-out boxes as block quotes; bullets and numbered lists; two-column lists such as a contents page.",
      auto_4: "Pseudo-code and schema blocks as code blocks with indentation.",
      auto_5: "Paragraphs and references broken by page or column breaks joined back together.",
      auto_6: "Figures extracted (embedded or as files) with the caption as alt text.",
      auto_7: "Korean and other CJK text wrapped in the middle of a word joined back without a stray space; circled-number and 가./나. items kept on their own lines; Wingdings and Symbol characters shown as the symbols they depict.",
      manual_h: "Still worth a look by hand",
      manual_1: "Figures are raster images: their contents are not transcribed into text.",
      manual_2: "Multi-column body text, footnotes and equations are converted as plain paragraphs.",
      manual_3: "Scanned PDFs have no text layer and need OCR first.",
      footer: '<a href="https://github.com/Wanderkind/pdf-to-md-converter">Source on GitHub</a> · Licensed under the <a href="https://github.com/Wanderkind/pdf-to-md-converter/blob/main/LICENSE">GNU AGPL-3.0</a> (built on <a href="https://github.com/pymupdf/PyMuPDF">PyMuPDF</a>) · Command line: <code>python -m pdf2md file.pdf</code>',
      dl_md: "Download .md",
      dl_zip: "Download .zip",
      copy: "Copy Markdown",
      copied: "Copied",
      tab_preview: "Preview",
      tab_original: "Original PDF",
      tab_split: "Side by side",
      tab_source: "Markdown",
      badge_busy: "Converting…",
      badge_done: "Done",
      badge_check: "Check text",
      badge_failed: "Failed",
      stats: "{pages|page|pages} · {tables|table|tables} · {images|image|images} · {words|word|words}",
      stats_no_images: "{pages|page|pages} · {tables|table|tables} · {removed|image|images} removed · {words|word|words}",
      check_ok: "Text check passed: all {n} words of the PDF body are in the Markdown.",
      check_ok_merged: "Text check passed: all {n} words of the PDF body are in the Markdown ({m} words of repeated table headers merged).",
      check_missing: "Some words were not found in the Markdown: {list}",
      hidden_summary: "Hidden text skipped: {words|word|words} covered by opaque shapes painted over them, on {pages|page|pages}.",
      breaks_summary: "Line breaks the layout could not decide: {joined} rejoined and {apart} kept apart using words printed elsewhere in this PDF, {undecided} left as printed.",
      warnings_title: "{n|warning|warnings} (the printed form was kept where the PDF could not decide):",
      conv_failed: "Conversion failed: {msg}",
      preview_unavailable: "Preview unavailable (renderer did not load). Use the Markdown tab.",
      rendering: "Rendering pages…",
      render_failed: "Could not render the PDF: {msg}",
      open_pdf: "Open the original PDF in a new tab",
      page_n: "Page {n}",
      page_alt: "{name}, page {n}",
    },
    ko: {
      title: "PDF → 마크다운 변환기",
      description: "레이아웃을 보존해 PDF를 마크다운으로 변환합니다. 모든 처리는 브라우저 안에서 이루어집니다.",
      heading: "PDF → 마크다운",
      lede: "보고서 형식의 PDF를 레이아웃을 살려 마크다운으로 변환합니다. 제목, 표, 강조 상자, 목록, 코드 블록, 그림을 재구성하고, 본문의 모든 단어를 보존하며, 결과마다 PDF와 대조해 검사합니다.",
      privacy: "모든 처리가 브라우저 안에서 이루어집니다(WebAssembly로 컴파일된 Python + PyMuPDF). PDF 파일은 어디에도 업로드되지 않습니다.",
      language: "언어",
      appearance: "보기 설정",
      show: "보이기",
      hide: "숨기기",
      color: "색상",
      theme_system: "시스템 설정",
      theme_light: "밝게",
      theme_dark: "어둡게",
      engine_preparing: "변환기 준비 중…",
      engine_runtime: "Python 런타임 불러오는 중…",
      engine_pymupdf: "PDF 엔진(PyMuPDF) 불러오는 중…",
      engine_starting: "변환기 시작 중…",
      engine_ready: "변환기 준비 완료",
      engine_failed: "변환기를 시작하지 못했습니다: {msg}",
      drop_title: "PDF 파일을 여기에 끌어다 놓으세요",
      drop_hint: "또는 클릭해서 파일 선택",
      sample_q: "PDF가 없나요?",
      sample_btn: "예제 PDF로 해 보기",
      sample_view: "원본 보기",
      options: "옵션",
      images: "이미지",
      img_embed: ".md 파일에 포함",
      img_embed_hint: "(파일 하나로 완결)",
      img_assets: "이미지를 별도 파일로",
      img_assets_hint: "(assets 폴더가 든 .zip)",
      img_none: "이미지 모두 제거",
      img_none_hint: "(텍스트만, 이미지 파일 없음)",
      opt_markers: "페이지 표시",
      opt_markers_hint: "(화면에 보이지 않는 <code>&lt;!-- Page N --&gt;</code> 주석)",
      opt_merge: "다음 페이지로 이어지는 표 합치기",
      opt_running: "반복되는 머리글·바닥글·쪽 번호 제거",
      auto_h: "자동으로 변환되는 것",
      auto_1: "글자 크기에 따른 제목 단계, 제목을 한 줄로 합친 가운데 정렬 표지.",
      auto_2: "셀 단위로 다시 만든 표: 줄바꿈된 셀, 머리글 행, 머리글 없는 키·값 표, 다음 페이지로 이어지는 표까지.",
      auto_3: "음영 강조 상자는 인용 블록으로, 글머리 기호·번호 목록, 목차 같은 2단 목록.",
      auto_4: "의사 코드와 스키마 블록은 들여쓰기를 살린 코드 블록으로.",
      auto_5: "페이지나 단 나눔으로 끊긴 문단과 참고문헌 항목을 다시 이어 붙임.",
      auto_6: "그림을 추출(파일에 포함 또는 별도 파일)하고 캡션을 대체 텍스트로 사용.",
      auto_7: "단어 중간에서 줄이 바뀐 한국어·한중일 텍스트는 공백 없이 다시 이어 붙이고, ①②③이나 가./나. 항목은 줄마다 나누며, Wingdings·Symbol 글꼴 문자는 원래 기호로 표시.",
      manual_h: "직접 확인하면 좋은 것",
      manual_1: "그림은 래스터 이미지라서 그 안의 내용은 텍스트로 옮겨지지 않습니다.",
      manual_2: "여러 단으로 된 본문, 각주, 수식은 일반 문단으로 변환됩니다.",
      manual_3: "스캔한 PDF는 텍스트 층이 없으므로 먼저 OCR을 거쳐야 합니다.",
      footer: '<a href="https://github.com/Wanderkind/pdf-to-md-converter">GitHub 소스 코드</a> · <a href="https://github.com/Wanderkind/pdf-to-md-converter/blob/main/LICENSE">GNU AGPL-3.0</a> 라이선스 (<a href="https://github.com/pymupdf/PyMuPDF">PyMuPDF</a> 기반) · 명령줄: <code>python -m pdf2md file.pdf</code>',
      dl_md: ".md 다운로드",
      dl_zip: ".zip 다운로드",
      copy: "마크다운 복사",
      copied: "복사됨",
      tab_preview: "미리보기",
      tab_original: "원본 PDF",
      tab_split: "나란히 보기",
      tab_source: "마크다운",
      badge_busy: "변환 중…",
      badge_done: "완료",
      badge_check: "텍스트 확인 필요",
      badge_failed: "실패",
      stats: "{pages}쪽 · 표 {tables}개 · 그림 {images}개 · {words}단어",
      stats_no_images: "{pages}쪽 · 표 {tables}개 · 그림 {removed}개 제거 · {words}단어",
      check_ok: "텍스트 검사 통과: PDF 본문의 {n}단어가 모두 마크다운에 있습니다.",
      check_ok_merged: "텍스트 검사 통과: PDF 본문의 {n}단어가 모두 마크다운에 있습니다(반복된 표 머리글 {m}단어는 합쳐짐).",
      check_missing: "마크다운에서 찾지 못한 단어가 있습니다: {list}",
      hidden_summary: "가려진 텍스트 제외: 위에 칠해진 불투명 도형에 덮인 {words}단어({pages}쪽)를 건너뛰었습니다.",
      breaks_summary: "레이아웃만으로 판단할 수 없는 줄바꿈: 이 PDF의 다른 곳에 인쇄된 낱말을 근거로 {joined}곳은 붙이고 {apart}곳은 띄웠으며, {undecided}곳은 인쇄된 그대로 두었습니다.",
      warnings_title: "경고 {n}건 (PDF만으로 판단할 수 없는 곳은 인쇄된 형태를 그대로 두었습니다):",
      conv_failed: "변환 실패: {msg}",
      preview_unavailable: "미리보기를 표시할 수 없습니다(렌더러를 불러오지 못함). 마크다운 탭을 이용하세요.",
      rendering: "페이지를 그리는 중…",
      render_failed: "PDF를 표시하지 못했습니다: {msg}",
      open_pdf: "원본 PDF를 새 탭에서 열기",
      page_n: "{n}쪽",
      page_alt: "{name}, {n}쪽",
    },
  };

  function detect() {
    try {
      var saved = localStorage.getItem(KEY);
      if (LANGS.indexOf(saved) >= 0) return saved;
    } catch (e) { /* ignore */ }
    var prefs = navigator.languages || [navigator.language || "en"];
    for (var i = 0; i < prefs.length; i++) {
      var code = String(prefs[i]).toLowerCase().slice(0, 2);
      if (LANGS.indexOf(code) >= 0) return code;
    }
    return "en";
  }

  var lang = detect();
  document.documentElement.lang = lang;

  function format(str, vars) {
    return str.replace(/\{(\w+)(?:\|([^|}]*)\|([^}]*))?\}/g, function (m, k, one, other) {
      if (!vars || !(k in vars)) return m;
      var v = vars[k];
      var text = typeof v === "number" ? v.toLocaleString(lang) : String(v);
      if (one !== undefined) text += " " + (v === 1 ? one : other);
      return text;
    });
  }

  function t(key, vars) {
    var s = (STRINGS[lang] && STRINGS[lang][key]) || STRINGS.en[key] || key;
    return format(s, vars);
  }

  function varsOf(el) {
    try {
      return el.dataset.i18nVars ? JSON.parse(el.dataset.i18nVars) : null;
    } catch (e) {
      return null;
    }
  }

  function apply(root) {
    root = root || document;
    var els = root.querySelectorAll("[data-i18n],[data-i18n-html],[data-i18n-alt],[data-i18n-aria]");
    for (var i = 0; i < els.length; i++) {
      var el = els[i], v = varsOf(el);
      if (el.dataset.i18n) el.textContent = t(el.dataset.i18n, v);
      if (el.dataset.i18nHtml) el.innerHTML = t(el.dataset.i18nHtml, v);
      if (el.dataset.i18nAlt) el.setAttribute("alt", t(el.dataset.i18nAlt, v));
      if (el.dataset.i18nAria) el.setAttribute("aria-label", t(el.dataset.i18nAria, v));
    }
    if (root === document) {
      document.title = t("title");
      var meta = document.querySelector('meta[name="description"]');
      if (meta) meta.setAttribute("content", t("description"));
      var btns = document.querySelectorAll("[data-lang]");
      for (var j = 0; j < btns.length; j++) {
        btns[j].setAttribute("aria-pressed", String(btns[j].dataset.lang === lang));
      }
    }
  }

  /* Point an element at a message key (and values) and render it now. */
  function set(el, key, vars) {
    el.dataset.i18n = key;
    if (vars) el.dataset.i18nVars = JSON.stringify(vars);
    else delete el.dataset.i18nVars;
    el.textContent = t(key, vars);
  }

  function setLang(next) {
    if (LANGS.indexOf(next) < 0 || next === lang) return;
    lang = next;
    try {
      localStorage.setItem(KEY, next);
    } catch (e) { /* private mode */ }
    document.documentElement.lang = lang;
    apply(document);
    document.dispatchEvent(new CustomEvent("langchange", { detail: { lang: lang } }));
  }

  window.i18n = {
    t: t, apply: apply, set: set, setLang: setLang,
    get lang() { return lang; },
  };

  document.addEventListener("DOMContentLoaded", function () {
    apply(document);
    var btns = document.querySelectorAll("[data-lang]");
    for (var i = 0; i < btns.length; i++) {
      btns[i].addEventListener("click", function (e) {
        setLang(e.currentTarget.dataset.lang);
      });
    }
  });
})();
