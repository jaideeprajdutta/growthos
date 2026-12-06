import { BrandMark } from "@/components/shared/brand";

/**
 * Backwards-compatible atom for the brand mark.
 *
 * Delegates to `BrandMark` so there is exactly one asset reference in the
 * codebase. Kept for the landing intro splash, which needs its own art
 * direction on top of the shared mark.
 */
export function BrandLogo({
  className,
  priority = false,
}: {
  className?: string;
  priority?: boolean;
}) {
  return <BrandMark priority={priority} className={className} />;
}
