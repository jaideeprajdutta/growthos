import { motion } from "@/lib/motion";
import { cn } from "@/lib/utils";
import type { ReactNode } from "react";

interface EmptyStateProps {
  title: string;
  description: string;
  icon?: ReactNode;
  action?: ReactNode;
  className?: string;
}

export function EmptyState({ title, description, icon, action, className }: EmptyStateProps) {
  return (
    <div
      className={cn(
        "flex flex-col items-start justify-center gap-5 rounded-[var(--radius-card)] border border-dashed border-line-strong bg-bg-muted/40 px-6 py-12 sm:px-10",
        motion.fade,
        className
      )}
    >
      {icon ? (
        <div className="flex h-10 w-10 items-center justify-center rounded-full border border-line-strong bg-bg-raised text-fg-muted">
          {icon}
        </div>
      ) : null}
      <div className="space-y-2">
        <h3 className="font-display text-[1.6rem] leading-[0.95] text-fg sm:text-[1.9rem]">{title}</h3>
        <p className="max-w-md text-[13px] leading-relaxed text-fg-muted">{description}</p>
      </div>
      {action ? <div>{action}</div> : null}
    </div>
  );
}
