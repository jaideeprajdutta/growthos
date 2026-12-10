import { useId } from "react";
import { cn } from "@/lib/utils";
import type { TextareaHTMLAttributes } from "react";

interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string;
  hint?: string;
  error?: string;
}

const BASE =
  "w-full rounded-[var(--radius-sm)] border border-line-strong bg-bg-deep px-3 py-2.5 text-sm leading-relaxed text-fg transition-colors placeholder:text-fg-subtle/80 hover:border-fg/25 focus:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/25 disabled:cursor-not-allowed disabled:opacity-50";

export function Textarea({ label, hint, error, className, ...props }: TextareaProps) {
  const generatedId = useId();
  const textareaId = props.id ?? props.name ?? generatedId;
  return (
    <div className="flex flex-col gap-1.5">
      {label ? (
        <label htmlFor={textareaId} className="text-[11px] font-semibold uppercase tracking-[0.1em] text-fg-muted">
          {label}
        </label>
      ) : null}
      <textarea
        id={textareaId}
        className={cn(
          BASE,
          "min-h-28 resize-y",
          error && "border-destructive focus:border-destructive focus-visible:ring-destructive/25",
          className
        )}
        {...props}
        aria-invalid={error ? true : props["aria-invalid"]}
      />
      {error ? (
        <p className="text-xs text-destructive">{error}</p>
      ) : hint ? (
        <p className="text-xs leading-relaxed text-fg-subtle">{hint}</p>
      ) : null}
    </div>
  );
}
