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
  "w-full rounded-md border border-line-strong bg-bg-raised px-3 py-2 text-sm text-fg shadow-[0_1px_0_0_rgb(28_25_20_/_0.02)] transition-colors placeholder:text-fg-subtle focus:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/20 disabled:cursor-not-allowed disabled:opacity-60";

export function Input({ label, hint, error, startIcon, endIcon, className, ...props }: InputProps) {
  const inputId = props.id ?? props.name;
  return (
    <div className="flex flex-col gap-1.5">
      {label ? <label htmlFor={inputId} className="text-[13px] font-medium text-fg">{label}</label> : null}
      <span className="relative flex items-center">
        {startIcon ? <span className="pointer-events-none absolute left-3 text-fg-subtle">{startIcon}</span> : null}
        <input id={inputId} className={cn(BASE, error && "border-destructive focus:border-destructive focus-visible:ring-destructive/20", startIcon && "pl-10", endIcon && "pr-10", className)} {...props} />
        {endIcon ? <span className="pointer-events-none absolute right-3 text-fg-subtle">{endIcon}</span> : null}
      </span>
      {error ? (
        <p className="text-xs text-destructive">{error}</p>
      ) : hint ? (
        <p className="text-xs text-fg-muted">{hint}</p>
      ) : null}
    </div>
  );
}
