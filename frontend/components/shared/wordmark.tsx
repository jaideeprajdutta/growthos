import { cn } from "@/lib/utils";

/**
 * The GrowthOS wordmark: a red mark box plus the display voice.
 *
 * GROWTH and OS are set as one name but with a deliberate hair of tracking
 * between them, so the two words read as a lockup instead of colliding at
 * display sizes.
 */
export function Wordmark({
  compact = false,
  className,
  markClassName,
  labelClassName,
}: {
  compact?: boolean;
  className?: string;
  markClassName?: string;
  labelClassName?: string;
}) {
  return (
    <span className={cn("flex min-w-0 items-center gap-2.5", className)}>
      <span
        className={cn(
          "flex h-8 w-8 shrink-0 items-center justify-center bg-logo-red font-display text-[1.1rem] leading-none text-cream",
          markClassName
        )}
        aria-hidden="true"
      >
        G
      </span>
      {!compact ? (
        <span
          className={cn(
            "truncate font-display text-[1.35rem] leading-none tracking-[0.01em] text-fg",
            labelClassName
          )}
        >
          Growth<span className="ml-[0.12em] text-accent-text">OS</span>
        </span>
      ) : null}
    </span>
  );
}
