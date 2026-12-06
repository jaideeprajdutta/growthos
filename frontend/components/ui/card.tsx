import { cn } from "@/lib/utils";
import type { HTMLAttributes } from "react";

/** Raised panel on the soot canvas. No shadow — depth comes from stacking. */
export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn("rounded-[var(--radius-card)] border border-line bg-bg-raised", className)}
      {...props}
    />
  );
}

export function CardHeader({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("flex flex-col gap-1.5", className)} {...props} />;
}

export function CardTitle({ className, ...props }: HTMLAttributes<HTMLHeadingElement>) {
  return (
    <h2
      className={cn("font-display text-[1.45rem] leading-[0.95] text-fg sm:text-[1.6rem]", className)}
      {...props}
    />
  );
}

export function CardDescription({ className, ...props }: HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn("text-[13px] leading-relaxed text-fg-muted", className)} {...props} />;
}

export function CardContent({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("", className)} {...props} />;
}

export function CardFooter({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("flex items-center gap-2", className)} {...props} />;
}

/**
 * Section heading used across modules: an editorial title with an optional
 * hairline rule and an action slot. Keeps every module's rhythm identical.
 */
export function SectionHeading({
  title,
  description,
  aside,
  action,
  className,
  id,
}: {
  title: string;
  description?: string;
  aside?: string;
  action?: React.ReactNode;
  className?: string;
  id?: string;
}) {
  return (
    <div className={cn("mb-4 flex flex-wrap items-end justify-between gap-x-6 gap-y-3", className)}>
      <div className="min-w-0">
        <h2 id={id} className="font-display text-[1.5rem] leading-[0.95] text-fg sm:text-[1.75rem]">
          {title}
        </h2>
        {description ? (
          <p className="mt-2 max-w-2xl text-[13px] leading-relaxed text-fg-muted">{description}</p>
        ) : null}
      </div>
      {aside || action ? (
        <div className="flex shrink-0 items-center gap-3">
          {aside ? <p className="meta">{aside}</p> : null}
          {action}
        </div>
      ) : null}
    </div>
  );
}
