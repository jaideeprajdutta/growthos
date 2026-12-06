/**
 * Atmospheric hero backdrop.
 *
 * Three oversized, very soft light pools in the GrowthOS palette drift on
 * long, slow loops behind the type, with a fine grain layer on top. It is
 * deliberately quiet: movement should be felt, not watched.
 *
 * Pure CSS transforms on blurred radial shapes: no canvas, no video, no
 * animation library. `prefers-reduced-motion` freezes it via the global rule.
 */
export function AnimatedBackdrop() {
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
      {/* Light pools. Opacity stays low so cream type keeps its contrast. */}
      <div className="gs-drift-a absolute left-[-18%] top-[-28%] h-[72vh] w-[72vw] rounded-full bg-[radial-gradient(closest-side,rgb(245_28_32/0.16),transparent_72%)] blur-3xl" />
      <div className="gs-drift-b absolute right-[-22%] top-[6%] h-[64vh] w-[58vw] rounded-full bg-[radial-gradient(closest-side,rgb(244_243_227/0.10),transparent_70%)] blur-3xl" />
      <div className="gs-drift-c absolute bottom-[-34%] left-[18%] h-[58vh] w-[66vw] rounded-full bg-[radial-gradient(closest-side,rgb(199_197_172/0.10),transparent_72%)] blur-3xl" />

      {/* A single hairline horizon keeps the composition editorial, not hazy. */}
      <div className="absolute inset-x-[7.5%] bottom-[18%] h-px bg-gradient-to-r from-transparent via-line-strong/60 to-transparent" />

      {/* Fine grain: a static SVG noise tile, not an animated texture. */}
      <div className="grain absolute inset-0 opacity-[0.16]" />
      {/* Soften the bottom into the next section so sheets stack cleanly. */}
      <div className="absolute inset-x-0 bottom-0 h-48 bg-gradient-to-b from-transparent to-bg" />
    </div>
  );
}
