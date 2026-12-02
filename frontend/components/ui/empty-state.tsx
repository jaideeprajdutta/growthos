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
        "flex flex-col items-center justify-center gap-4 rounded-lg border border-dashed border-line-strong bg-bg-muted/40 px-6 py-12 text-center",
        className
      )}
    >
      {icon ? <div className="text-fg-subtle">{icon}</div> : null}
      <div className="space-y-1.5">
        <h3 className="font-display text-lg text-fg">{title}</h3>
        <p className="mx-auto max-w-sm text-sm leading-relaxed text-fg-muted">{description}</p>
      </div>
      {action ? <div className="pt-1">{action}</div> : null}
    </div>
  );
}
