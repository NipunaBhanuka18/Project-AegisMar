/*
 * AegisMar dashboard theme bootstrap (W7-01).
 *
 * Loaded synchronously in <head> (same origin, allowed by script-src 'self') so the saved or
 * system theme is applied before first paint, without a light/dark flash. Only the values
 * "light" and "dark" are ever read from or written to localStorage; anything else is ignored.
 * The toggle button itself is wired up in app.js.
 */
"use strict";

(function () {
  const KEY = "aegismar-theme";
  let theme = null;
  try {
    theme = window.localStorage.getItem(KEY);
  } catch (_) {
    theme = null; // storage disabled (private mode, blocked cookies): follow the system
  }
  if (theme !== "light" && theme !== "dark") {
    const dark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    theme = dark ? "dark" : "light";
  }
  document.documentElement.setAttribute("data-theme", theme);
})();
