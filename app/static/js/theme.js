// Light and dark theme. A classic script in the head, so the page never paints in the wrong one.
(() => {
  const KEY = "linefit_theme";
  const system = window.matchMedia("(prefers-color-scheme: dark)");
  const root = document.documentElement;

  // Storage can be blocked; the choice then lasts until the next page.
  function stored() {
    try {
      return localStorage.getItem(KEY);
    } catch {
      return null;
    }
  }

  function apply(theme) {
    root.dataset.theme = theme;
    document.getElementById("theme-toggle")?.setAttribute("aria-pressed", String(theme === "dark"));
  }

  // Follows the system until the visitor picks a theme.
  const current = () => stored() || (system.matches ? "dark" : "light");

  apply(current());
  system.addEventListener("change", () => apply(current()));
  // Another tab changed it.
  window.addEventListener("storage", (e) => e.key === KEY && apply(current()));
  // Paper is white.
  window.addEventListener("beforeprint", () => { root.dataset.theme = "light"; });
  window.addEventListener("afterprint", () => apply(current()));
  document.addEventListener("DOMContentLoaded", () => {
    apply(root.dataset.theme);
    document.getElementById("theme-toggle").addEventListener("click", () => {
      const theme = root.dataset.theme === "dark" ? "light" : "dark";
      try {
        localStorage.setItem(KEY, theme);
      } catch {
        // Nothing to do: the theme still changes on this page.
      }
      apply(theme);
    });
  });
})();
