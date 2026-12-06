import { BrandLogo } from "@/components/shared/brand-logo";
import { cn } from "@/lib/utils";

/**
 * The GrowthOS wordmark: the graphic mark plus the display voice.
 *
 * GROWTH and OS are set as one name but with a deliberate hair of tracking
 * between them, so the two words read as a lockup instead of colliding at
 * display sizes. The label keeps a line-height taller than its cap height so
 * Anton's capitals are never clipped.
 */
export function Wordmark({
  compact = false,
  priority = false,
  className,
  markClassName,
  labelClassName,
}: {
  compact?: boolean;
  priority?: boolean;
  className?: string;
  markClassName?: string;
  labelClassName?: string;
}) {
  return (
    <span className={cn("flex min-w-0 items-center gap-2.5", className)}>
      <BrandLogo priority={priority} className={markClassName} />
      {!compact ? (
        <span
          className={cn(
            "whitespace-nowrap font-display text-[1.35rem] leading-[1.15] tracking-[0.01em] text-fg",
            labelClassName
          )}
        >
          Growth<span className="ml-[0.12em] text-accent-text">OS</span>
        </span>
      ) : null}
    </span>
  );
}
