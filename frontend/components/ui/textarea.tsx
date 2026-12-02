import { cn } from "@/lib/utils";
import type { TextareaHTMLAttributes } from "react";

interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string;
  hint?: string;
  error?: string;
}

const BASE =
  "w-full rounded-md border border-line-strong bg-bg-raised px-3 py-2 text-sm leading-relaxed text-fg shadow-[0_1px_0_0_rgb(28_25_20_/_0.02)] transition-colors placeholder:text-fg-subtle focus:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/20 disabled:cursor-not-allowed disabled:opacity-60";

export function Textarea({ label, hint, error, className, ...props }: TextareaProps) {
  const textareaId = props.id ?? props.name;
  return (
    <div className="flex flex-col gap-1.5">
      {label ? <label htmlFor={textareaId} className="text-[13px] font-medium text-fg">{label}</label> : null}
      <textarea id={textareaId} className={cn(BASE, "min-h-24 resize-y", error && "border-destructive focus:border-destructive focus-visible:ring-destructive/20", className)} {...props} />
      {error ? <p className="text-xs text-destructive">{error}</p> : hint ? <p className="text-xs text-fg-muted">{hint}</p> : null}
    </div>
  );
}
