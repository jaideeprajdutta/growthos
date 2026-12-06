"use client";

import { useCallback, useEffect, useRef, useState } from "react";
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

  /**
   * Length of the path as it is actually painted.
   *
   * The stroke is non-scaling, so the browser evaluates the dash pattern in
   * the rendered (screen) coordinate space, while getTotalLength() reports
   * user-space units. Walk the real path through the screen CTM and sum the
   * rendered distance so one dash covers exactly one oval.
   */
  const measure = useCallback(() => {
    const path = pathRef.current;
    const matrix = path?.getScreenCTM();
    if (!path || !matrix) return 0;
    const total = path.getTotalLength();
    const point = path.ownerSVGElement?.createSVGPoint();
    if (!point) return 0;
    const steps = 400;
    let length = 0;
    let previous: { x: number; y: number } | null = null;
    for (let i = 0; i <= steps; i++) {
      const current = path.getPointAtLength((total * i) / steps).matrixTransform(matrix);
      if (previous) length += Math.hypot(current.x - previous.x, current.y - previous.y);
      previous = { x: current.x, y: current.y };
    }
    return length;
  }, []);

  useEffect(() => {
    if (!drawOnMount) return;
    const path = pathRef.current;
    const svg = path?.ownerSVGElement;
    if (!path || !svg) return;

    // A hair of margin so the final dash covers the path end under the cap.
    const length = measure() + 4;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    // Commit from a frame callback, never synchronously in the effect: first
    // hide the stroke, then let the browser paint that state before
    // transitioning the offset to zero. Two frames guarantees the transition
    // starts from the hidden state instead of flashing the full oval.
    let frame = requestAnimationFrame(() => {
      if (reduced) {
        setDash({ length, offset: 0 });
        return;
      }
      // Begin with a short visible lead instead of a zero-length dash: the
      // stroke flows out of the starting point like a pencil touching down,
      // rather than sitting as a stationary dot before it moves.
      setDash({ length, offset: length - 10 });
      frame = requestAnimationFrame(() => setDash({ length, offset: 0 }));
    });

    // The rendered length changes with the viewport: keep the dash in sync so
    // the completed oval never develops a gap after a resize.
    const observer = new ResizeObserver(() => {
      const next = measure() + 4;
      setDash((current) => {
        if (!current) return current;
        if (current.offset === 0) return { length: next, offset: 0 };
        const remaining = current.offset / current.length;
        return { length: next, offset: next * remaining };
      });
    });
    observer.observe(svg);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [drawOnMount, measure]);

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
        d="M148 9C79 6 19 28 10 60c-9 33 46 51 126 52 79 2 147-16 154-47 6-29-49-52-124-55-6 0-12-0.5-18-1c-3.45-0.15-6.88-0.24-10.28-0.27"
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
