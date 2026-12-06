"use client";

import { BrandLogo } from "@/components/shared/brand-logo";
import { cn } from "@/lib/utils";

/**
 * Short brand moment before the public landing page.
 *
 * Pure black stage with only the mark, then a 500ms fade/scale away while the
 * hero headline starts its entrance. Rendered only by the landing page, so it
 * never appears on auth or dashboard routes.
 */
export function IntroSplash({ fading }: { fading: boolean }) {
  return (
    <div
      aria-hidden="true"
      data-intro-splash={fading ? "fading" : "logo"}
      className={cn(
        "fixed inset-0 z-[70] flex items-center justify-center bg-black transition-[opacity,transform] duration-500 ease-[cubic-bezier(0.22,1,0.36,1)]",
        fading ? "pointer-events-none scale-95 opacity-0" : "scale-100 opacity-100"
      )}
    >
      <BrandLogo priority className="gs-intro-mark h-24 w-auto sm:h-28" />
    </div>
  );
}
