import { useId } from "react";
import { cn } from "@/lib/utils";
import type { InputHTMLAttributes, ReactNode } from "react";

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  hint?: string;
  error?: string;
  startIcon?: ReactNode;
  endIcon?: ReactNode;
}

const BASE =
  "w-full rounded-[var(--radius-sm)] border border-line-strong bg-bg-deep px-3 py-2.5 text-sm text-fg transition-colors placeholder:text-fg-subtle/80 hover:border-fg/25 focus:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/25 disabled:cursor-not-allowed disabled:opacity-50";

export function Input({ label, hint, error, startIcon, endIcon, className, ...props }: InputProps) {
  const generatedId = useId();
  const inputId = props.id ?? props.name ?? generatedId;
  return (
    <div className="flex flex-col gap-1.5">
      {label ? (
        <label htmlFor={inputId} className="text-[11px] font-semibold uppercase tracking-[0.1em] text-fg-muted">
          {label}
        </label>
      ) : null}
      <span className="relative flex items-center">
        {startIcon ? <span className="pointer-events-none absolute left-3 text-fg-subtle">{startIcon}</span> : null}
        <input
          id={inputId}
          className={cn(
            BASE,
            error && "border-destructive focus:border-destructive focus-visible:ring-destructive/25",
            startIcon && "pl-10",
            endIcon && "pr-10",
            className
          )}
          {...props}
          aria-invalid={error ? true : props["aria-invalid"]}
        />
        {endIcon ? <span className="pointer-events-none absolute right-3 text-fg-subtle">{endIcon}</span> : null}
      </span>
      {error ? (
        <p className="text-xs text-destructive">{error}</p>
      ) : hint ? (
        <p className="text-xs leading-relaxed text-fg-subtle">{hint}</p>
      ) : null}
    </div>
  );
}
