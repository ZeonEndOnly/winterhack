/* Light or dark. Loaded in the head, before anything is drawn, so the page never flashes the wrong one.
   Follows the device until the person picks; their choice is then remembered. */
(() => {
  const system = matchMedia("(prefers-color-scheme: dark)"), root = document.documentElement;
  let chosen = null;
  try { chosen = localStorage.getItem("theme"); } catch { /* private mode */ }

  function apply() {
    const dark = chosen ? chosen === "dark" : system.matches;
    root.dataset.theme = dark ? "dark" : "light";
    document.querySelector("meta[name=theme-color]").content = dark ? "#071225" : "#12305a";
    document.querySelector("#theme")?.setAttribute("aria-pressed", String(dark));
    document.dispatchEvent(new Event("theme"));
  }
  apply();
  system.addEventListener("change", apply);
  document.addEventListener("DOMContentLoaded", () => {
    apply();
    document.querySelector("#theme").addEventListener("click", () => {
      chosen = root.dataset.theme === "dark" ? "light" : "dark";
      try { localStorage.setItem("theme", chosen); } catch { /* private mode */ }
      apply();
    });
  });
})();
