import { cn } from "@/lib/utils";
import type { HTMLAttributes } from "react";

export type BadgeColor = "default" | "blue" | "green" | "amber" | "red" | "cream";

const COLORS: Record<BadgeColor, string> = {
  default: "border-line-strong bg-bg-muted text-fg-muted",
  blue: "border-accent/40 bg-accent-soft text-accent-text",
  green: "border-success/30 bg-success-soft text-success",
  amber: "border-warning/30 bg-warning-soft text-warning",
  red: "border-destructive/30 bg-destructive-soft text-destructive",
  cream: "border-transparent bg-fg text-bg",
};

export function Badge({
  color = "default",
  className,
  ...props
}: HTMLAttributes<HTMLSpanElement> & { color?: BadgeColor }) {
  return (
    <span
      className={cn(
        "inline-flex max-w-full items-center gap-1 overflow-hidden whitespace-nowrap rounded-[var(--radius-xs)] border px-1.5 py-0.5 text-[10px] font-semibold uppercase leading-4 tracking-[0.09em]",
        COLORS[color],
        className
      )}
      {...props}
    />
  );
}
