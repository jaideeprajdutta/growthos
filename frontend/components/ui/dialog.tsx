"use client";

import { createContext, useContext, useEffect, useId, useRef, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { motion } from "@/lib/motion";
import { usePresence } from "@/lib/use-presence";
import { isTopOverlay, registerOverlay, unregisterOverlay, OVERLAY_Z_BASE } from "@/lib/overlay-stack";
import { lockBodyScroll, unlockBodyScroll } from "@/lib/scroll-lock";
import { cn } from "@/lib/utils";
import type { ReactNode } from "react";

interface DialogProps {
  open: boolean;
  onClose: () => void;
  title?: string;
  description?: string;
  children: ReactNode;
  className?: string;
  "aria-label"?: string;
}

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

const subscribeNoop = () => () => {};

// A dialog rendered inside another dialog's children is one layer deeper, so
// its overlay and backdrop always paint above its parent.
const OverlayDepthContext = createContext(0);

export function Dialog({ open, onClose, title, description, children, className, "aria-label": ariaLabel }: DialogProps) {
  const id = useId();
  const depth = useContext(OverlayDepthContext);
  const zIndex = OVERLAY_Z_BASE + depth;
  const panelRef = useRef<HTMLDivElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const onCloseRef = useRef(onClose);
  const { present, exiting } = usePresence(open);
  // The portal target only exists in the browser. The server snapshot is
  // false, so the first client pass matches the server HTML exactly.
  const mounted = useSyncExternalStore(subscribeNoop, () => true, () => false);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open || !mounted) return;
    registerOverlay(id, depth);
    lockBodyScroll();
    previousFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const panel = panelRef.current;
    const focusable = Array.from(panel?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []);
    (focusable.find((element) => element.getAttribute("aria-label") === "Close") ?? focusable[0] ?? panel)?.focus();

    const onKeyDown = (event: KeyboardEvent) => {
      if (!isTopOverlay(id)) return;
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key !== "Tab") return;
      // Recompute on every Tab: dialogs add and remove controls while open.
      const current = Array.from(panel?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []);
      if (current.length === 0) {
        event.preventDefault();
        panel?.focus();
        return;
      }
      const first = current[0];
      const last = current[current.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      unregisterOverlay(id);
      unlockBodyScroll();
      previousFocusRef.current?.focus();
    };
  }, [open, mounted, id, depth]);

  if (!present || !mounted) return null;

  return createPortal(
    <OverlayDepthContext.Provider value={depth + 1}>
      <div
        style={{ zIndex }}
        className={cn("fixed inset-0 z-50", exiting && "pointer-events-none")}
        role="dialog"
      aria-modal="true"
      aria-hidden={exiting || undefined}
      aria-label={ariaLabel ?? title ?? "Dialog"}
    >
      <div
        className={cn("absolute inset-0 bg-black/75", exiting ? motion.backdropExit : motion.backdrop)}
        onClick={onClose}
        aria-hidden="true"
      />
      <div className="thin-scroll absolute inset-0 overflow-y-auto overscroll-contain">
        <div className="flex min-h-full items-end justify-center sm:items-center sm:p-6">
          <div
            ref={panelRef}
            tabIndex={-1}
            className={cn(
              "relative w-full max-w-md rounded-t-[1.75rem] border border-line-strong bg-bg-raised outline-none sm:rounded-[1rem] sm:shadow-[0_0_0_1px_rgba(0,0,0,0.6)]",
              "max-h-[92dvh] overflow-y-auto overscroll-contain thin-scroll",
              exiting ? motion.panelExit : motion.panel,
              className
            )}
          >
            <div className="sticky top-0 z-10 flex items-start justify-between gap-4 border-b border-line bg-bg-raised px-5 py-4 sm:px-6">
              <div className="min-w-0">
                {title ? <h2 className="font-display text-[1.4rem] leading-[1] text-fg">{title}</h2> : null}
                {description ? (
                  <p className="mt-2 text-[13px] leading-relaxed text-fg-muted">{description}</p>
                ) : null}
              </div>
              <button
                type="button"
                aria-label="Close"
                onClick={onClose}
                className="-mr-1 flex h-9 w-9 shrink-0 items-center justify-center rounded-[0.35rem] border border-transparent text-fg-muted transition-colors hover:border-line-strong hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
              >
                <X className="h-4.5 w-4.5" />
              </button>
            </div>
            <div className="px-5 py-5 sm:px-6">{children}</div>
          </div>
        </div>
      </div>
      </div>
    </OverlayDepthContext.Provider>,
    document.body
  );
}
