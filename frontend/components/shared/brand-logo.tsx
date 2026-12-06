import Image from "next/image";
import { cn } from "@/lib/utils";

/**
 * The GrowthOS graphic mark, as supplied (1536×1024, black on transparency).
 *
 * The product is soot-black, so the mark is inverted to cream on dark
 * surfaces. The asset itself is never modified, stretched or cropped.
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
      className={cn("h-8 w-auto shrink-0 invert", className)}
    />
  );
}
