import { cn } from "@/lib/utils";
import { motion } from "@/lib/motion";
import type { ButtonHTMLAttributes } from "react";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "destructive" | "ink";
export type ButtonSize = "sm" | "md" | "lg";

const VARIANTS: Record<ButtonVariant, string> = {
  // Hero red block: the one loud action on a screen.
  primary:
    "bg-accent-fill text-on-accent hover:bg-accent-fill-hover active:translate-y-px",
  // Hairline block on the soot canvas.
  secondary:
    "border border-line-strong bg-transparent text-fg hover:border-fg/35 hover:bg-bg-raised active:translate-y-px",
  ghost: "text-fg-muted hover:bg-bg-raised hover:text-fg",
  destructive:
    "border border-destructive/45 bg-destructive-soft text-destructive hover:border-destructive/70 hover:bg-destructive/15",
  // Bone block: cream fill carrying the soot label.
  ink: "bg-fg text-bg hover:bg-cream/90 active:translate-y-px",
};

const SIZES: Record<ButtonSize, string> = {
  sm: "h-8 rounded-[var(--radius-xs)] px-2.5 text-[10.5px] tracking-[0.1em]",
  md: "h-10 rounded-[var(--radius-sm)] px-4 text-[11px] tracking-[0.09em]",
  lg: "h-12 rounded-[var(--radius-md)] px-6 text-[12px] tracking-[0.08em]",
};

const BASE = `inline-flex cursor-pointer select-none items-center justify-center gap-2 whitespace-nowrap font-semibold uppercase ${motion.control} focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-2 focus-visible:ring-offset-bg disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-45`;

/** Shared recipe so links can look like buttons without nesting a <button>. */
export function buttonClasses({
  variant = "secondary",
  size = "md",
  className,
}: { variant?: ButtonVariant; size?: ButtonSize; className?: string } = {}) {
  return cn(BASE, SIZES[size], VARIANTS[variant], className);
}

export function Button({
  variant = "secondary",
  size = "md",
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant; size?: ButtonSize }) {
  return <button type="button" className={buttonClasses({ variant, size, className })} {...props} />;
}
