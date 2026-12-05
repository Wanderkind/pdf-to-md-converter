// SPDX-License-Identifier: AGPL-3.0-or-later
/* Light / Dark / System colour theme. Loaded in <head> without defer so the theme is
 * applied before the first paint (no flash of the wrong theme). The choice is stored in
 * localStorage; "system" follows prefers-color-scheme, including live changes. */
(function () {
  "use strict";
  var KEY = "pdf2md-theme";
  var MODES = ["light", "dark", "system"];
  var media = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

  function stored() {
    try {
      var v = localStorage.getItem(KEY);
      return MODES.indexOf(v) >= 0 ? v : "system";
    } catch (e) {
      return "system";
    }
  }

  function apply(mode) {
    var dark = mode === "dark" || (mode === "system" && !!media && media.matches);
    var root = document.documentElement;
    root.setAttribute("data-theme", dark ? "dark" : "light");
    root.setAttribute("data-theme-mode", mode);
  }

  apply(stored());

  if (media) {
    var onChange = function () {
      if (stored() === "system") apply("system");
    };
    if (media.addEventListener) media.addEventListener("change", onChange);
    else if (media.addListener) media.addListener(onChange);
  }

  document.addEventListener("DOMContentLoaded", function () {
    var radios = document.querySelectorAll('input[name="theme"]');
    var current = stored();
    for (var i = 0; i < radios.length; i++) {
      radios[i].checked = radios[i].value === current;
      radios[i].addEventListener("change", function (e) {
        var mode = e.target.value;
        try {
          localStorage.setItem(KEY, mode);
        } catch (err) { /* private mode: keep the choice for this visit only */ }
        apply(mode);
      });
    }
  });
})();
