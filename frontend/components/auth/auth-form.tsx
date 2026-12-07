"use client";

import { Suspense, useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowRight, Eye, EyeOff } from "lucide-react";
import { useAuth } from "@/components/auth/auth-provider";
import { BrandLoader } from "@/components/shared/brand";
import { Wordmark } from "@/components/shared/wordmark";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MarkerUnderline } from "@/components/ui/marker";
import { useToast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api";
import { motion } from "@/lib/motion";
import { cn } from "@/lib/utils";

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

function BrandLockup({ className }: { className?: string }) {
  return (
    <Link href="/" className={className} aria-label="GrowthOS home">
      <Wordmark priority size="auth" />
    </Link>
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
  const [slowSubmit, setSlowSubmit] = useState(false);

  // Long waits are almost always the free-tier backend waking up; say so
  // rather than leaving the button on "Please wait…" with no explanation.
  useEffect(() => {
    if (!submitting) return;
    const timer = window.setTimeout(() => setSlowSubmit(true), 3_000);
    return () => window.clearTimeout(timer);
  }, [submitting]);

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
    setSlowSubmit(false);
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
    <div className="grid min-h-dvh bg-bg lg:grid-cols-[1.06fr_0.94fr]">
      {/* Editorial statement panel — hidden on small screens so the form leads. */}
      <aside className="relative hidden flex-col justify-between overflow-hidden border-r border-line bg-bg-deep px-10 py-10 lg:flex xl:px-14">
        <div className="pointer-events-none absolute inset-0 hairline-grid opacity-60" aria-hidden="true" />
        <div
          className="pointer-events-none absolute -bottom-40 -left-32 h-[28rem] w-[28rem] rounded-full bg-[radial-gradient(circle,rgba(245,28,32,0.22),transparent_68%)]"
          aria-hidden="true"
        />

        <div className="relative">
          <BrandLockup />
        </div>

        <div className="relative max-w-2xl py-10">
          <p className="eyebrow text-accent-text">Growth operating system</p>
          <h2 className="mt-5 font-display display-xl text-fg">
            Evidence in.
            <span className="mt-[0.07em] block">
              <span className="relative inline-block text-accent glow-red">
                Growth
                <MarkerUnderline className="absolute -bottom-[0.16em] left-0 h-4 w-full" color="var(--cream)" />
              </span>{" "}
              out.
            </span>
          </h2>
          <p className="mt-7 max-w-md text-sm leading-relaxed text-fg-muted">
            Research, diagnosis, opportunities, experiments and execution in one private workspace. Every
            recommendation traces back to recorded evidence.
          </p>

          <ol className="mt-10 grid grid-cols-2 gap-x-8">
            {WORKFLOW.map((step, index) => (
              <li
                key={step}
                className="flex items-baseline gap-3 border-t border-line py-2.5 first:border-t-0 [&:nth-child(2)]:border-t-0"
              >
                <span className="text-[10px] font-semibold tracking-[0.12em] text-fg-subtle">
                  {String(index + 1).padStart(2, "0")}
                </span>
                <span className="text-[12px] font-semibold uppercase tracking-[0.08em] text-fg">{step}</span>
              </li>
            ))}
          </ol>
        </div>

        <p className="relative max-w-sm text-[10px] font-semibold uppercase leading-relaxed tracking-[0.14em] text-fg-subtle">
          Private workspace · first-party analytics · no demo metrics or invented results
        </p>
      </aside>

      <div className="flex min-h-dvh flex-col px-4 py-8 sm:px-8 sm:py-10 lg:px-12">
        <div className="lg:hidden">
          <BrandLockup />
        </div>

        <div className={cn("m-auto w-full max-w-[27rem] py-10", motion.page)}>
          <p className="eyebrow text-accent-text">{isRegister ? "Create workspace" : "Welcome back"}</p>
          <h1 className="mt-3 font-display display-md text-fg">
            {isRegister ? "Create your account" : "Sign in"}
          </h1>
          <p className="mt-3 text-[13px] leading-relaxed text-fg-muted">
            {isRegister
              ? "Create a private workspace for your growth data."
              : "Sign in to continue the growth loop for your workspace."}
          </p>

          <form className="mt-8 space-y-4" onSubmit={handleSubmit}>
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
              className="inline-flex min-h-9 items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-[0.1em] text-fg-muted transition-colors hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
            >
              {showPassword ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              {showPassword ? "Hide passwords" : "Show passwords"}
            </button>

            {error ? (
              <p role="alert" className="border border-destructive/40 bg-destructive-soft px-3 py-2.5 text-[13px] text-destructive">
                {error}
              </p>
            ) : null}

            <Button type="submit" variant="primary" size="lg" className="w-full" disabled={submitting}>
              {submitting ? "Please wait…" : isRegister ? "Create account" : "Sign in"}
              {submitting ? null : <ArrowRight className="h-4 w-4" aria-hidden="true" />}
            </Button>
            {submitting && slowSubmit ? (
              <p className="text-[11px] leading-relaxed text-fg-subtle">
                The workspace is waking up. The first request on the free tier can take up to a minute.
              </p>
            ) : null}
          </form>

          <div className="mt-7 border-t border-line pt-5">
            <p className="text-[13px] text-fg-muted">
              {isRegister ? (
                <>
                  Already have an account?{" "}
                  <Link
                    href={`/login${nextQuery}`}
                    className="font-semibold text-fg underline decoration-accent decoration-2 underline-offset-4 transition-colors hover:text-accent-text"
                  >
                    Sign in
                  </Link>
                </>
              ) : (
                <>
                  New to GrowthOS?{" "}
                  <Link
                    href={`/register${nextQuery}`}
                    className="font-semibold text-fg underline decoration-accent decoration-2 underline-offset-4 transition-colors hover:text-accent-text"
                  >
                    Create an account
                  </Link>
                </>
              )}
            </p>
          </div>

          <p className="mt-6 text-[10px] font-semibold uppercase leading-relaxed tracking-[0.13em] text-fg-subtle">
            Your workspace and data stay private to your account.
          </p>
        </div>
      </div>
    </div>
  );
}

function AuthFormFallback() {
  return (
    <div className="flex min-h-dvh items-center justify-center bg-bg px-6">
      <BrandLoader label="Loading sign-in…" />
    </div>
  );
}
