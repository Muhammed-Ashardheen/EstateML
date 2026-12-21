/* Global UI helpers, CSRF header utilities, and Dark Mode toggle for EstateML */
window.EstateMLSecurity = {
  getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? (meta.getAttribute("content") || "").trim() : "";
  },
  buildHeaders(extraHeaders = {}) {
    const headers = Object.assign({}, extraHeaders);
    const token = this.getCsrfToken();
    if (token) {
      headers["X-CSRF-Token"] = token;
    }
    return headers;
  },
};

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".saas-card, .kpi-card").forEach((el) => {
    el.style.willChange = "transform";
  });

  const toggleBtn = document.getElementById("themeToggle");
  const toggleIcon = document.getElementById("themeToggleIcon");
  const toggleLabel = document.getElementById("themeToggleLabel");

  function applyThemeUI(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    document.documentElement.setAttribute("data-bs-theme", theme);
    if (toggleIcon) {
      toggleIcon.className = theme === "dark" ? "bi bi-sun-fill" : "bi bi-moon-stars-fill";
    }
    if (toggleLabel) {
      toggleLabel.textContent = theme === "dark" ? "Light" : "Dark";
    }
    if (toggleBtn) {
      toggleBtn.setAttribute(
        "aria-label",
        theme === "dark" ? "Switch to light mode" : "Switch to dark mode"
      );
    }
  }

  const initialTheme = document.documentElement.getAttribute("data-theme") || "light";
  applyThemeUI(initialTheme);

  if (toggleBtn) {
    toggleBtn.addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
      const next = current === "dark" ? "light" : "dark";
      try {
        localStorage.setItem("estateml-theme", next);
      } catch (e) {}
      applyThemeUI(next);
      window.dispatchEvent(new CustomEvent("estateml:themechange", { detail: { theme: next } }));
    });
  }
});
