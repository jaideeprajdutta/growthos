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

export function Select({ id, label, hint, error, options, value, onChange, className, disabled, placeholder, "aria-label": ariaLabel }: SelectProps) {
  return (
    <div className="flex flex-col gap-1.5">
      {label ? <label htmlFor={id} className="text-[13px] font-medium text-fg">{label}</label> : null}
      <span className="relative flex items-center">
        <select
          id={id}
          aria-label={ariaLabel}
          className={cn(
            "w-full appearance-none rounded-md border border-line-strong bg-bg-raised py-2 pl-3 pr-9 text-sm text-fg shadow-[0_1px_0_0_rgb(28_25_20_/_0.02)] transition-colors focus:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/20 disabled:cursor-not-allowed disabled:opacity-60",
            error && "border-destructive focus:border-destructive focus-visible:ring-destructive/20",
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
      {error ? <p className="text-xs text-destructive">{error}</p> : hint ? <p className="text-xs text-fg-muted">{hint}</p> : null}
    </div>
  );
}
