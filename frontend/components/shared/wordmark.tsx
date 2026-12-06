import { BrandLockup, type BrandMarkSize } from "@/components/shared/brand";

/**
 * The GrowthOS wordmark: the graphic mark plus the display voice.
 *
 * Kept as the stable public wrapper around `BrandLockup` so every existing
 * call site (landing navbar, footer, dashboard rail) automatically uses the
 * centralized brand component. `size` selects a context variant; the
 * class overrides remain for one-off art direction.
 */
export function Wordmark({
  compact = false,
  priority = false,
  size = "inline",
  className,
  markClassName,
  labelClassName,
}: {
  compact?: boolean;
  priority?: boolean;
  size?: BrandMarkSize;
  className?: string;
  markClassName?: string;
  labelClassName?: string;
}) {
  return (
    <BrandLockup
      compact={compact}
      priority={priority}
      size={size}
      className={className}
      markClassName={markClassName}
      labelClassName={labelClassName}
    />
  );
}
