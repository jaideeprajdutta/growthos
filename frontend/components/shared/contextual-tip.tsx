"use client";

import { useCallback, useSyncExternalStore, type ReactNode } from "react";
import { Info, X } from "lucide-react";
import { cn } from "@/lib/utils";

interface ContextualTipProps {
  /** Stable id — dismissal is remembered per id in localStorage. */
  id: string;
  title?: string;
  children: ReactNode;
  className?: string;
}

const STORAGE_PREFIX = "growthos:tip:";
const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function getServerSnapshot() {
  return false;
}

function notify() {
  for (const listener of listeners) listener();
}

/** A small, dismissible piece of guidance that stays out of the main workflow. */
export function ContextualTip({ id, title = "Good to know", children, className }: ContextualTipProps) {
  const storageKey = `${STORAGE_PREFIX}${id}`;
  const getSnapshot = useCallback(() => {
    try {
      return window.localStorage.getItem(storageKey) === "dismissed";
    } catch {
      return false;
    }
  }, [storageKey]);

  // The server snapshot keeps hydration stable; the client snapshot resolves after mount.
  const dismissed = useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
  if (dismissed) return null;

  function dismiss() {
    try {
      window.localStorage.setItem(storageKey, "dismissed");
    } catch {
      // Private browsing or disabled storage: dismiss for this render only.
    }
    notify();
  }

  return (
    <aside
      role="note"
      aria-label={title}
      className={cn(
        "flex items-start gap-3 border-l-2 border-accent/40 bg-bg-muted/40 px-4 py-3 text-sm text-fg-muted",
        className
      )}
    >
      <Info className="mt-0.5 h-4 w-4 shrink-0 text-fg-subtle" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p className="text-[13px] font-medium text-fg">{title}</p>
        <div className="mt-0.5 text-xs leading-relaxed">{children}</div>
      </div>
      <button
        type="button"
        aria-label={`Dismiss ${title} tip`}
        onClick={dismiss}
        className="-mr-1 shrink-0 rounded-md p-1 text-fg-subtle transition-colors hover:bg-bg-raised hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
      >
        <X className="h-4 w-4" aria-hidden="true" />
      </button>
    </aside>
  );
}
