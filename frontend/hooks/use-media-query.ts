"use client";

import { useCallback, useSyncExternalStore } from "react";

/**
 * Hydration-safe media query.
 *
 * The server snapshot is always `false`, so the first client render matches the
 * server markup; React then re-renders with the real value. Components can use
 * this to render a single representation (table or cards) instead of shipping
 * both and hiding one with CSS.
 */
export function useMediaQuery(query: string): boolean {
  const subscribe = useCallback(
    (onChange: () => void) => {
      const list = window.matchMedia(query);
      list.addEventListener("change", onChange);
      return () => list.removeEventListener("change", onChange);
    },
    [query]
  );

  const getSnapshot = useCallback(() => window.matchMedia(query).matches, [query]);
  const getServerSnapshot = useCallback(() => false, []);

  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}
