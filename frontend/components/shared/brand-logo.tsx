import Image from "next/image";
import { cn } from "@/lib/utils";

/**
 * The GrowthOS graphic mark, exactly as supplied (1536×1024, RGBA).
 *
 * The mark is already cream-on-red-on-transparent, so it is shown as-is on the
 * soot surfaces: no recolouring, no stretching, no cropping.
 */
export function BrandLogo({
  className,
  priority = false,
}: {
  className?: string;
  priority?: boolean;
}) {
  return (
    <Image
      src="/brand/growthos-mark.png"
      alt=""
      aria-hidden="true"
      width={1536}
      height={1024}
      loading={priority ? "eager" : "lazy"}
      fetchPriority={priority ? "high" : "auto"}
      className={cn("h-8 w-auto shrink-0", className)}
    />
  );
}
