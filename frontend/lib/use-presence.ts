"use client";

import { useEffect, useState } from "react";
import { MOTION_EXIT_MS } from "@/lib/motion";

/**
 * Keeps an element mounted for one short exit animation after `open` turns
 * false. Purely presentational: focus management, scroll locking and ARIA stay
 * with the component that owns them.
 */
export function usePresence(open: boolean, exitMs = MOTION_EXIT_MS) {
  const [present, setPresent] = useState(open);
  const [exiting, setExiting] = useState(false);
  const [wasOpen, setWasOpen] = useState(open);

  // Derived state during render: React's documented pattern for adjusting
  // state when a prop changes (no setState inside an effect).
  if (open !== wasOpen) {
    setWasOpen(open);
    if (open) {
      setPresent(true);
      setExiting(false);
    } else if (present) {
      setExiting(true);
    }
  }

  useEffect(() => {
    if (open || !exiting) return;
    const timer = window.setTimeout(() => {
      setPresent(false);
      setExiting(false);
    }, exitMs);
    return () => window.clearTimeout(timer);
  }, [open, exiting, exitMs]);

  return { present, exiting };
}
