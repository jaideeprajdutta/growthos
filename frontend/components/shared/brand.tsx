import Image from "next/image";
import { motion } from "@/lib/motion";
import { cn } from "@/lib/utils";

/**
 * The single official GrowthOS brand mark.
 *
 * The supplied asset (1536x1024, RGBA, cream G + red arrow on transparency) is
 * never recreated or recoloured. Its illustration occupies only the middle
 * ~35% x 44% of the canvas, so the larger sizes pair with negative side
 * margins: the visible artwork, not its transparent padding, is what gets
 * sized and aligned. Proportions and transparency are preserved everywhere.
 */
export const BRAND_MARK_SRC = "/brand/growthos-mark.png";
export const BRAND_MARK_INTRINSIC = { width: 1536, height: 1024 } as const;

const MARK_SIZES = {
  /** Default inline mark used by the editorial wordmark. */
  inline: "h-8 -mx-[15px]",
  /** Landing navbar and auth lockups. */
  nav: "h-10 -mx-[19px]",
  /** Expanded dashboard sidebar. */
  rail: "h-9 -mx-[17px]",
  /** Collapsed sidebar and mobile header. */
  compact: "h-8 -mx-[15px]",
  /** Large authentication statement panel. */
  auth: "h-12 -mx-[23px]",
  /** Loading screens: mark only, centred. */
  loader: "h-14",
} as const;

export type BrandMarkSize = keyof typeof MARK_SIZES;

const LABEL_SIZES: Record<BrandMarkSize, string> = {
  inline: "text-[1.35rem]",
  nav: "text-[1.35rem]",
  rail: "text-[1.35rem]",
  compact: "text-[1.35rem]",
  auth: "text-[1.5rem]",
  loader: "text-[1.35rem]",
};

export function BrandMark({
  size = "inline",
  priority = false,
  className,
}: {
  size?: BrandMarkSize;
  priority?: boolean;
  className?: string;
}) {
  return (
    <Image
      src={BRAND_MARK_SRC}
      alt=""
      aria-hidden="true"
      width={BRAND_MARK_INTRINSIC.width}
      height={BRAND_MARK_INTRINSIC.height}
      loading={priority ? "eager" : "lazy"}
      fetchPriority={priority ? "high" : "auto"}
      className={cn("aspect-[3/2] w-auto max-w-none shrink-0 object-contain", MARK_SIZES[size], className)}
    />
  );
}

/**
 * Mark + GrowthOS label. The label is the display voice with a hair of
 * tracking between GROWTH and OS so the two read as one lockup.
 */
export function BrandLockup({
  size = "inline",
  compact = false,
  priority = false,
  className,
  markClassName,
  labelClassName,
}: {
  size?: BrandMarkSize;
  compact?: boolean;
  priority?: boolean;
  className?: string;
  markClassName?: string;
  labelClassName?: string;
}) {
  return (
    <span className={cn("flex min-w-0 items-center gap-2.5", className)}>
      <BrandMark size={size} priority={priority} className={markClassName} />
      {!compact ? (
        <span
          className={cn(
            "whitespace-nowrap font-display leading-[1.15] tracking-[0.01em] text-fg",
            LABEL_SIZES[size],
            labelClassName
          )}
        >
          Growth<span className="ml-[0.12em]">OS</span>
        </span>
      ) : null}
    </span>
  );
}

/**
 * Loading treatment: the mark breathing gently, no fake progress.
 * Screen readers get the status text; the mark itself is decorative.
 */
export function BrandLoader({
  label = "Loading GrowthOS…",
  className,
}: {
  label?: string;
  className?: string;
}) {
  return (
    <div role="status" className={cn("flex flex-col items-center gap-4 text-center", className)}>
      <span className={cn("inline-block", motion.breathe)}>
        <BrandMark size="loader" priority />
      </span>
      <span className="meta">{label}</span>
    </div>
  );
}
