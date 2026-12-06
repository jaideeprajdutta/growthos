"use client";

import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";

/**
 * Hand-drawn marker strokes. They are decorative only, always aria-hidden and
 * deliberately rare: one or two per screen, never on operational data.
 */
export function MarkerUnderline({
  className,
  color = "var(--hero-red)",
}: {
  className?: string;
  color?: string;
}) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 240 18"
      preserveAspectRatio="none"
      className={cn("pointer-events-none h-3 w-full", className)}
      fill="none"
    >
      <path
        d="M3 10.2C38 5.1 78 3.1 118 4.2c36 1 73 3.6 119 1.1"
        stroke={color}
        strokeWidth="3.5"
        strokeLinecap="round"
        vectorEffect="non-scaling-stroke"
      />
      <path
        d="M18 15.4c42-2.3 88-2.6 132-1"
        stroke={color}
        strokeWidth="1.5"
        strokeLinecap="round"
        opacity="0.55"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}

export function MarkerCircle({
  className,
  color = "var(--cream)",
  drawOnMount = false,
}: {
  className?: string;
  color?: string;
  /** Animate the existing path once, as if it were being drawn by hand. */
  drawOnMount?: boolean;
}) {
  const pathRef = useRef<SVGPathElement>(null);
  const [dash, setDash] = useState<{ length: number; offset: number } | null>(null);

  useEffect(() => {
    if (!drawOnMount) return;
    const path = pathRef.current;
    if (!path) return;
    // Real path length, measured from the rendered geometry.
    const length = path.getTotalLength();
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setDash({ length, offset: 0 });
      return;
    }
    // Hide the stroke first, then let the browser paint that state before
    // transitioning the offset to zero. Two frames guarantees the transition
    // starts from the hidden state instead of flashing the full oval.
    setDash({ length, offset: length });
    let frame = requestAnimationFrame(() => {
      frame = requestAnimationFrame(() => setDash({ length, offset: 0 }));
    });
    return () => cancelAnimationFrame(frame);
  }, [drawOnMount]);

  const drawStyle = drawOnMount
    ? dash
      ? {
          strokeDasharray: `${dash.length} ${dash.length}`,
          strokeDashoffset: dash.offset,
          // Duration and curve live with the rest of the motion vocabulary.
          transition:
            dash.offset === 0 ? "stroke-dashoffset var(--motion-draw) var(--motion-ease-draw)" : undefined,
        }
      : { visibility: "hidden" as const }
    : undefined;

  return (
    <svg
      aria-hidden="true"
      // Measured bounds of the path below (getBBox in the browser:
      // 9.037 8.727 281.411 103.424). Keeping them exact means the wrapper's
      // width/height/offsets map 1:1 to the visible loop instead of being
      // diluted by empty viewBox margin. The non-scaling 2.5px stroke paints
      // half its width outside these bounds, so the svg must not clip: hence
      // overflow-visible rather than an arbitrarily inflated viewBox.
      viewBox="9.04 8.73 281.41 103.42"
      preserveAspectRatio="none"
      className={cn("pointer-events-none absolute inset-0 h-full w-full overflow-visible", className)}
      fill="none"
    >
      <path
        ref={pathRef}
        d="M148 9C79 6 19 28 10 60c-9 33 46 51 126 52 79 2 147-16 154-47 6-29-49-52-124-55-15 0-29 1-42 3"
        stroke={color}
        strokeWidth="2.5"
        strokeLinecap="round"
        vectorEffect="non-scaling-stroke"
        style={drawStyle}
      />
    </svg>
  );
}

export function SparkMark({ className, color = "var(--hero-red)" }: { className?: string; color?: string }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 32 32"
      className={cn("pointer-events-none h-6 w-6", className)}
      fill="none"
    >
      <path d="M16 2v28M2 16h28M6 6l20 20M26 6L6 26" stroke={color} strokeWidth="2.5" strokeLinecap="round" />
    </svg>
  );
}
