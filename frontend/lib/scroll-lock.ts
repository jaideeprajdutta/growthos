/**
 * Reference-counted body scroll lock.
 *
 * Overlays (dialogs, the mobile navigation drawer) can overlap during a
 * transition. Each lock increments a shared count, so closing one overlay
 * never re-enables scrolling underneath another that is still open.
 *
 * Hiding the document scrollbar would otherwise shift the whole page
 * horizontally by its width, so the same width is added as body padding while
 * locked and removed afterwards. The padding is re-synced on resize (for
 * example a desktop-to-phone resize while a dialog is open). Browsers with
 * overlay scrollbars (mobile) report zero width and are left untouched.
 */
let locks = 0;
let previousOverflow = "";
let previousPaddingRight = "";
let basePaddingRight = 0;
let resizeHandler: (() => void) | null = null;

function scrollbarWidth(): number {
  return Math.max(0, window.innerWidth - document.documentElement.clientWidth);
}

function syncPadding() {
  const width = scrollbarWidth();
  document.body.style.paddingRight = width > 0 ? `${basePaddingRight + width}px` : previousPaddingRight;
}

export function lockBodyScroll() {
  if (typeof document === "undefined") return;
  if (locks === 0) {
    const body = document.body;
    previousOverflow = body.style.overflow;
    previousPaddingRight = body.style.paddingRight;
    basePaddingRight = Number.parseFloat(window.getComputedStyle(body).paddingRight) || 0;
    body.style.overflow = "hidden";
    syncPadding();
    resizeHandler = syncPadding;
    window.addEventListener("resize", resizeHandler);
  }
  locks += 1;
}

export function unlockBodyScroll() {
  if (typeof document === "undefined") return;
  locks = Math.max(0, locks - 1);
  if (locks === 0) {
    if (resizeHandler) window.removeEventListener("resize", resizeHandler);
    resizeHandler = null;
    document.body.style.overflow = previousOverflow;
    document.body.style.paddingRight = previousPaddingRight;
  }
}
