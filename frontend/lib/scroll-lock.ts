/**
 * Reference-counted body scroll lock.
 *
 * Overlays (dialogs, the mobile navigation drawer) can overlap during a
 * transition. Each lock increments a shared count, so closing one overlay
 * never re-enables scrolling underneath another that is still open.
 */
let locks = 0;
let previousOverflow = "";

export function lockBodyScroll() {
  if (typeof document === "undefined") return;
  if (locks === 0) {
    previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
  }
  locks += 1;
}

export function unlockBodyScroll() {
  if (typeof document === "undefined") return;
  locks = Math.max(0, locks - 1);
  if (locks === 0) document.body.style.overflow = previousOverflow;
}
