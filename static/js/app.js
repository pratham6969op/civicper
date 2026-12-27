/* CivicFix shared utilities: theme, toast, lightbox, reliable Leaflet map setup */
(function () {
  const THEME_KEY = "civicfix_theme";

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", theme === "dark" ? "#081110" : "#0b6e5c");
  }

  function initTheme() {
    const saved = localStorage.getItem(THEME_KEY);
    if (saved === "light" || saved === "dark") {
      applyTheme(saved);
    } else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
      applyTheme("dark");
    } else {
      applyTheme("light");
    }

    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
        localStorage.setItem(THEME_KEY, next);
        applyTheme(next);
      });
    });
  }

  let toastTimer = null;
  function showToast(message) {
    let el = document.getElementById("cf-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "cf-toast";
      el.className = "toast";
      el.setAttribute("role", "status");
      el.setAttribute("aria-live", "polite");
      document.body.appendChild(el);
    }
    el.textContent = message;
    el.classList.add("is-visible");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("is-visible"), 2600);
  }

  function initLightbox() {
    document.addEventListener("click", (e) => {
      const img = e.target.closest("[data-zoomable]");
      if (!img) return;
      const overlay = document.createElement("div");
      overlay.className = "lightbox";
      const large = document.createElement("img");
      large.src = img.currentSrc || img.src;
      large.alt = img.alt || "Preview";
      overlay.appendChild(large);
      overlay.addEventListener("click", () => overlay.remove());
      document.addEventListener(
        "keydown",
        function onEsc(ev) {
          if (ev.key === "Escape") {
            overlay.remove();
            document.removeEventListener("keydown", onEsc);
          }
        },
        { once: false }
      );
      document.body.appendChild(overlay);
    });
  }

  /**
   * Reliable Leaflet tile layer + automatic resize observer so maps never half-load.
   */
  function attachReliableTiles(map) {
    const primary = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap",
      maxZoom: 19,
    });
    let fallbackAdded = false;
    primary.on("tileerror", () => {
      if (fallbackAdded) return;
      fallbackAdded = true;
      L.tileLayer("https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png", {
        attribution: "&copy; OpenStreetMap &copy; CARTO",
        subdomains: "abcd",
        maxZoom: 19,
      }).addTo(map);
    });
    primary.addTo(map);
    return primary;
  }

  function keepMapSized(map, container) {
    const refresh = () => {
      if (!container || container.offsetWidth === 0 || container.offsetHeight === 0) return;
      map.invalidateSize({ animate: false });
    };
    requestAnimationFrame(refresh);
    setTimeout(refresh, 150);
    setTimeout(refresh, 400);
    window.addEventListener("resize", refresh);
    if ("ResizeObserver" in window && container) {
      const ro = new ResizeObserver(() => refresh());
      ro.observe(container);
    }
    return refresh;
  }

  let i18nTable = {};
  function loadI18n() {
    const el = document.getElementById("i18n-data");
    if (!el) return;
    try {
      i18nTable = JSON.parse(el.textContent) || {};
    } catch (_) {
      i18nTable = {};
    }
  }
  function tr(key, fallback) {
    if (i18nTable && Object.prototype.hasOwnProperty.call(i18nTable, key)) {
      return i18nTable[key];
    }
    return fallback !== undefined ? fallback : key;
  }
  loadI18n();

  window.CivicFix = { showToast, attachReliableTiles, keepMapSized, t: tr };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
      initTheme();
      initLightbox();
    });
  } else {
    initTheme();
    initLightbox();
  }
})();
