import { useId } from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

interface SelectProps {
  id?: string;
  label?: string;
  hint?: string;
  error?: string;
  options: { value: string; label: string }[];
  value: string;
  onChange: (value: string) => void;
  className?: string;
  disabled?: boolean;
  placeholder?: string;
  "aria-label"?: string;
}

export function Select({
  id,
  label,
  hint,
  error,
  options,
  value,
  onChange,
  className,
  disabled,
  placeholder,
  "aria-label": ariaLabel,
}: SelectProps) {
  const generatedId = useId();
  const selectId = id ?? generatedId;
  return (
    <div className="flex flex-col gap-1.5">
      {label ? (
        <label htmlFor={selectId} className="text-[11px] font-semibold uppercase tracking-[0.1em] text-fg-muted">
          {label}
        </label>
      ) : null}
      <span className="relative flex items-center">
        <select
          id={selectId}
          aria-label={ariaLabel}
          aria-invalid={error ? true : undefined}
          className={cn(
            "w-full cursor-pointer appearance-none rounded-[var(--radius-sm)] border border-line-strong bg-bg-deep py-2.5 pl-3 pr-9 text-sm text-fg transition-colors hover:border-fg/25 focus:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/25 disabled:cursor-not-allowed disabled:opacity-50",
            error && "border-destructive focus:border-destructive focus-visible:ring-destructive/25",
            className
          )}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          disabled={disabled}
        >
          <option value="">{placeholder ?? "Select…"}</option>
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <ChevronDown className="pointer-events-none absolute right-2.5 h-4 w-4 text-fg-subtle" aria-hidden="true" />
      </span>
      {error ? (
        <p className="text-xs text-destructive">{error}</p>
      ) : hint ? (
        <p className="text-xs leading-relaxed text-fg-subtle">{hint}</p>
      ) : null}
    </div>
  );
}
