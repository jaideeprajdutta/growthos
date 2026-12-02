import { cn } from "@/lib/utils";
import type { HTMLAttributes } from "react";

export type BadgeColor = "default" | "blue" | "green" | "amber" | "red";

const COLORS: Record<BadgeColor, string> = {
  default: "border-line bg-bg-muted text-fg-muted",
  blue: "border-accent/25 bg-accent-soft text-accent",
  green: "border-success/25 bg-success-soft text-success",
  amber: "border-warning/25 bg-warning-soft text-warning",
  red: "border-destructive/25 bg-destructive-soft text-destructive",
};

export function Badge({
  color = "default",
  className,
  ...props
}: HTMLAttributes<HTMLSpanElement> & { color?: BadgeColor }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-sm border px-2 py-0.5 font-mono text-[11px] font-medium leading-4 tracking-[0.01em]",
        COLORS[color],
        className
      )}
      {...props}
    />
  );
}
