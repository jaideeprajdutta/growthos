/**
 * Explicit overlay stacking for dialogs and the mobile navigation drawer.
 *
 * Overlays are portaled to `body`, so DOM order alone is fragile: a drawer and
 * a dialog can finish their exit animations in a different order than they
 * opened. A dialog's layer is derived from its nesting depth (a dialog rendered
 * inside another dialog is one level higher), and only the highest registered
 * overlay owns Escape/Tab/focus handling.
 */
export const OVERLAY_Z_BASE = 100;

const stack: { id: string; depth: number }[] = [];

/** Make an overlay part of the keyboard-handling stack. */
export function registerOverlay(id: string, depth = 0) {
  stack.push({ id, depth });
}

/** Remove one overlay; later overlays remain above it. */
export function unregisterOverlay(id: string) {
  const index = stack.map((entry) => entry.id).lastIndexOf(id);
  if (index >= 0) stack.splice(index, 1);
}

/** Whether this overlay is the topmost one allowed to handle keyboard input. */
export function isTopOverlay(id: string): boolean {
  if (stack.length === 0) return false;
  const maxDepth = Math.max(...stack.map((entry) => entry.depth));
  const top = [...stack].reverse().find((entry) => entry.depth === maxDepth);
  return top?.id === id;
}
