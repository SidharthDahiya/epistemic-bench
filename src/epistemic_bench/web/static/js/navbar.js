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

  let lastCollapsedWidth = 0;

  function syncNavbarLayout() {
    const isCurrentlyWide = header.classList.contains("is-wide");
    const headerWidth = header.clientWidth;

    // While collapsed, only re-measure when the header grows so shrinking doesn't thrash layout.
    if (!isCurrentlyWide && headerWidth <= lastCollapsedWidth && lastCollapsedWidth > 0) {
      return;
    }

    const wasOpen = !isCurrentlyWide && menu.matches(":popover-open");

    header.classList.add("is-measuring");
    menu.removeAttribute("popover");
    header.classList.add("is-wide");

    const fitsInline = inner.scrollWidth <= inner.clientWidth + 1;

    if (fitsInline) {
      lastCollapsedWidth = 0;
    } else {
      header.classList.remove("is-wide");
      menu.setAttribute("popover", "auto");
      lastCollapsedWidth = headerWidth;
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
    const ro = new ResizeObserver(() => syncNavbarLayout());
    ro.observe(header);
    ro.observe(menu);
  } else {
    window.addEventListener("resize", syncNavbarLayout, { passive: true });
  }

  syncNavbarLayout();
})();
