"use client";

import { Suspense, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowRight, Eye, EyeOff } from "lucide-react";
import { useAuth } from "@/components/auth/auth-provider";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api";

/** A fixed origin is enough to validate that `next` is a relative, same-origin path. */
const REDIRECT_BASE = "https://growthos.local";

const WORKFLOW = ["Research", "Diagnose", "Prioritise", "Experiment", "Execute", "Measure", "Learn"];

/** Never allow an open redirect: only local paths with an optional query/hash are accepted. */
export function sanitizeNext(raw: string | null): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.includes("\\") || /[\u0000-\u001F\u007F]/.test(raw)) {
    return "/";
  }
  try {
    const url = new URL(raw, REDIRECT_BASE);
    if (url.origin !== REDIRECT_BASE) return "/";
    return `${url.pathname}${url.search}${url.hash}`;
  } catch {
    return "/";
  }
}

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  // useSearchParams needs a Suspense boundary in the App Router; keep it inside this component
  // so the login/register routes do not need to change.
  return (
    <Suspense fallback={<AuthFormFallback />}>
      <AuthFormFields mode={mode} />
    </Suspense>
  );
}

function AuthFormFields({ mode }: { mode: "login" | "register" }) {
  const isRegister = mode === "register";
  const { login, register } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = sanitizeNext(searchParams.get("next"));
  const nextQuery = nextPath === "/" ? "" : `?next=${encodeURIComponent(nextPath)}`;
  const toast = useToast();
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (password.length < 8) {
      setError("Use a password of at least 8 characters.");
      return;
    }
    if (isRegister && password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      if (isRegister) {
        await register({ email: email.trim(), password, displayName: displayName.trim() });
        toast.success("Your workspace is ready.");
      } else {
        await login({ email: email.trim(), password });
        toast.success("Signed in successfully.");
      }
      router.replace(nextPath);
    } catch (caught) {
      const message = caught instanceof ApiError ? caught.message.replace(/^\d+:\s*/, "") : "Something went wrong.";
      setError(message);
      setSubmitting(false);
    }
  }

  return (
    <div className="grid min-h-screen bg-bg lg:grid-cols-[1.02fr_1fr]">
      <aside className="relative hidden flex-col justify-between overflow-hidden bg-bg-ink px-10 py-10 text-fg-on-ink lg:flex xl:px-14">
        <div className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full border border-line-ink opacity-60" aria-hidden="true" />
        <div className="pointer-events-none absolute -bottom-32 -left-20 h-80 w-80 rounded-full border border-line-ink opacity-40" aria-hidden="true" />

        <Link href="/" className="relative flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-[6px] bg-accent font-display text-lg leading-none text-on-accent">
            G
          </span>
          <span className="font-display text-xl tracking-tight text-fg-on-ink">GrowthOS</span>
        </Link>

        <div className="relative max-w-md">
          <p className="eyebrow text-accent">Growth operating system</p>
          <h2 className="mt-4 font-display text-[2.6rem] leading-[1.08] text-fg-on-ink xl:text-[3rem]">
            One connected loop from evidence to outcome.
          </h2>
          <p className="mt-4 text-sm leading-relaxed text-fg-on-ink-muted">
            Research, diagnosis, opportunities, experiments and execution in a single private workspace — every
            recommendation traceable to recorded evidence.
          </p>
          <ol className="mt-8 space-y-0">
            {WORKFLOW.map((step, index) => (
              <li key={step} className="flex items-center gap-3 border-t border-line-ink py-2.5 first:border-t-0">
                <span className="font-mono text-[10px] text-fg-on-ink-muted tabular-nums">
                  {String(index + 1).padStart(2, "0")}
                </span>
                <span className="text-sm text-fg-on-ink">{step}</span>
                <ArrowRight className="ml-auto h-3.5 w-3.5 text-line-ink" aria-hidden="true" />
              </li>
            ))}
          </ol>
        </div>

        <p className="relative max-w-sm text-[11px] leading-relaxed text-fg-on-ink-muted">
          Private workspace · first-party analytics · no demo metrics or invented results.
        </p>
      </aside>

      <div className="flex min-h-screen items-center justify-center px-4 py-12 sm:px-6">
        <div className="w-full max-w-md">
          <div className="mb-8 flex items-center gap-2.5 lg:hidden">
            <span className="flex h-8 w-8 items-center justify-center rounded-[6px] bg-accent font-display text-lg leading-none text-on-accent">
              G
            </span>
            <span className="font-display text-xl tracking-tight text-fg">GrowthOS</span>
          </div>

          <p className="eyebrow">{isRegister ? "Create workspace" : "Welcome back"}</p>
          <h1 className="mt-2 font-display text-[2rem] leading-tight text-fg">
            {isRegister ? "Create your account" : "Sign in"}
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-fg-muted">
            {isRegister
              ? "Create a private workspace for your growth data."
              : "Sign in to continue the growth loop for your workspace."}
          </p>

          <form className="mt-7 space-y-4" onSubmit={handleSubmit}>
            {isRegister ? (
              <Input
                label="Display name"
                name="displayName"
                autoComplete="name"
                required
                minLength={2}
                maxLength={100}
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
              />
            ) : null}
            <Input
              label="Email"
              name="email"
              type="email"
              autoComplete="email"
              required
              maxLength={255}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
            <Input
              label="Password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete={isRegister ? "new-password" : "current-password"}
              required
              minLength={8}
              maxLength={128}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              hint={isRegister ? "At least 8 characters." : undefined}
            />
            {isRegister ? (
              <Input
                label="Confirm password"
                name="confirmPassword"
                type={showPassword ? "text" : "password"}
                autoComplete="new-password"
                required
                minLength={8}
                maxLength={128}
                value={confirmPassword}
                onChange={(event) => setConfirmPassword(event.target.value)}
              />
            ) : null}

            <button
              type="button"
              aria-label={showPassword ? "Hide passwords" : "Show passwords"}
              aria-pressed={showPassword}
              onClick={() => setShowPassword((visible) => !visible)}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-fg-muted transition-colors hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/35"
            >
              {showPassword ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              {showPassword ? "Hide passwords" : "Show passwords"}
            </button>

            {error ? (
              <p role="alert" className="rounded-md border border-destructive/40 bg-destructive-soft px-3 py-2 text-sm text-destructive">
                {error}
              </p>
            ) : null}

            <Button type="submit" variant="primary" className="w-full" disabled={submitting}>
              {submitting ? "Please wait…" : isRegister ? "Create account" : "Sign in"}
            </Button>
          </form>

          <div className="mt-6 border-t border-line pt-5">
            <p className="text-center text-sm text-fg-muted">
              {isRegister ? (
                <>
                  Already have an account?{" "}
                  <Link href={`/login${nextQuery}`} className="font-medium text-fg underline decoration-line-strong underline-offset-4 transition-colors hover:text-accent">
                    Sign in
                  </Link>
                </>
              ) : (
                <>
                  New to GrowthOS?{" "}
                  <Link href={`/register${nextQuery}`} className="font-medium text-fg underline decoration-line-strong underline-offset-4 transition-colors hover:text-accent">
                    Create an account
                  </Link>
                </>
              )}
            </p>
          </div>

          <p className="mt-6 text-center text-[11px] leading-relaxed text-fg-subtle">
            Your workspace and data stay private to your account.
          </p>
        </div>
      </div>
    </div>
  );
}

function AuthFormFallback() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-bg px-6">
      <div className="flex flex-col items-center gap-3">
        <div className="h-7 w-7 animate-spin rounded-full border-2 border-line border-t-accent" aria-hidden="true" />
        <p className="text-sm text-fg-muted">Loading sign-in…</p>
      </div>
    </div>
  );
}
