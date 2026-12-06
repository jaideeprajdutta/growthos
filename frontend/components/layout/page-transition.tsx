"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { motion } from "@/lib/motion";

/**
 * Subtle fade plus a short upward drift whenever the route changes.
 *
 * Keyed by pathname so the CSS animation restarts on navigation. CSS-only:
 * nothing blocks routing or data fetching, and reduced-motion users get the
 * content instantly through the global media query.
 */
export function PageTransition({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  return (
    <div key={pathname} className={motion.page}>
      {children}
    </div>
  );
}
