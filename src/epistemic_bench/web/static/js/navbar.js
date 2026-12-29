/* Responsive single-tree site navigation (modern-web-guidance navbar pattern). */

(() => {
  "use strict";

  // Feature-detect native Popover API; load lightweight polyfill only when missing.
  if (!Object.hasOwn(HTMLElement.prototype, "popover")) {
    import("https://unpkg.com/@oddbird/popover-polyfill@latest/dist/popover.min.js").catch(
      () => {}
    );
  }

  const header = document.getElementById("siteHeader");
  const inner = header && header.querySelector(".header-inner");
  const menu = document.getElementById("site-menu");
  if (!header || !inner || !menu) return;

  // Sticky header subtle scroll shadow
  window.addEventListener(
    "scroll",
    () => header.classList.toggle("is-scrolled", window.scrollY > 12),
    { passive: true }
  );

  let lastMeasuredWidth = -1;

  function syncNavbarLayout(force = false) {
    const headerWidth = Math.round(header.clientWidth);
    if (headerWidth === 0) return;

    // Skip redundant measurements at the exact same width unless forced (e.g., fonts ready / tab return)
    if (!force && headerWidth === lastMeasuredWidth) {
      return;
    }
    lastMeasuredWidth = headerWidth;

    const isCurrentlyWide = header.classList.contains("is-wide");
    const wasOpen = !isCurrentlyWide && menu.matches(":popover-open");

    header.classList.add("is-measuring");
    menu.removeAttribute("popover");
    header.classList.add("is-wide");

    const fitsInline = inner.scrollWidth <= inner.clientWidth + 2;

    if (!fitsInline) {
      header.classList.remove("is-wide");
      menu.setAttribute("popover", "auto");
      if (wasOpen && typeof menu.showPopover === "function") {
        try {
          menu.showPopover();
        } catch (_) {
          // Ignore if top-layer transition is busy
        }
      }
    }

    requestAnimationFrame(() => header.classList.remove("is-measuring"));
  }

  // Close mobile popover when choosing an in-page anchor link
  menu.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      if (!header.classList.contains("is-wide") && typeof menu.hidePopover === "function") {
        try {
          menu.hidePopover();
        } catch (_) {}
      }
    });
  });

  if (typeof ResizeObserver === "function") {
    const ro = new ResizeObserver(() => syncNavbarLayout(false));
    ro.observe(header);
  } else {
    window.addEventListener("resize", () => syncNavbarLayout(false), { passive: true });
  }

  // Re-measure cleanly after web fonts load or when returning from another browser tab
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(() => syncNavbarLayout(true));
  }
  window.addEventListener("pageshow", () => syncNavbarLayout(true));
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) syncNavbarLayout(true);
  });

  syncNavbarLayout(true);
})();
