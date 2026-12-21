/* Synchronous pre-render theme initializer (CSP-compliant without unsafe-inline scripts) */
(function () {
  try {
    var saved = localStorage.getItem("estateml-theme");
    var prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    var theme = saved || (prefersDark ? "dark" : "light");
    document.documentElement.setAttribute("data-theme", theme);
    document.documentElement.setAttribute("data-bs-theme", theme);
  } catch (e) {}
})();
