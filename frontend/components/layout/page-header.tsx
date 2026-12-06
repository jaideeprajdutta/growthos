import Link from "next/link";
import type { ReactNode } from "react";

export function PageHeader({
  title,
  description,
  actions,
  eyebrow,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
  eyebrow?: string;
}) {
  return (
    <header className="mb-8 border-b border-line pb-8 sm:mb-10">
      <div className="flex flex-col gap-7 lg:flex-row lg:items-end lg:justify-between lg:gap-10">
        <div className="min-w-0">
          {eyebrow ? (
            <p className="mb-4 flex items-center gap-3">
              <span className="h-px w-7 shrink-0 bg-accent" aria-hidden="true" />
              <span className="eyebrow text-fg-muted">{eyebrow}</span>
            </p>
          ) : null}
          <h1 className="font-display display-lg max-w-[16ch] text-balance text-fg">{title}</h1>
          {description ? (
            <p className="mt-5 max-w-[62ch] text-[13.5px] leading-relaxed text-fg-muted sm:text-sm">
              {description}
            </p>
          ) : null}
        </div>
        {actions ? (
          <div className="flex shrink-0 flex-wrap items-center gap-2 lg:justify-end">{actions}</div>
        ) : null}
      </div>
    </header>
  );
}

export function Breadcrumbs({ items }: { items: { label: string; href?: string }[] }) {
  if (items.length === 0) return null;
  return (
    <nav aria-label="Breadcrumbs" className="mb-5">
      <ol className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-fg-subtle">
        {items.map((item, index) => (
          <li key={`${item.label}-${index}`} className="flex items-center gap-2">
            {index > 0 ? (
              <span className="text-line-strong" aria-hidden="true">
                /
              </span>
            ) : null}
            {item.href ? (
              <Link href={item.href} className="transition-colors hover:text-fg">
                {item.label}
              </Link>
            ) : (
              <span className="text-fg-muted" aria-current="page">
                {item.label}
              </span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}
