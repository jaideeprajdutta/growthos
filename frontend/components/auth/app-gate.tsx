"use client";

import { useEffect, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { sanitizeNext } from "@/components/auth/auth-form";
import { useAuth } from "@/components/auth/auth-provider";
import { LandingPage } from "@/components/landing/landing-page";
import { AppShell } from "@/components/layout/app-shell";
import { BrandLoader } from "@/components/shared/brand";
import { Button } from "@/components/ui/button";

const AUTH_ROUTES = new Set(["/login", "/register"]);

export function AppGate({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { status, user } = useAuth();
  const isAuthRoute = AUTH_ROUTES.has(pathname);
  // The root is the public landing page for visitors and the Overview for
  // signed-in users; every other route stays protected.
  const isRoot = pathname === "/";

  useEffect(() => {
    if (isAuthRoute && status === "authenticated") {
      // Read the query string in the effect so this gate stays compatible with prerendering.
      const next = sanitizeNext(new URLSearchParams(window.location.search).get("next"));
      router.replace(next);
      return;
    }
    if (!isAuthRoute && !isRoot && status === "unauthenticated") {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [isAuthRoute, isRoot, pathname, router, status]);

  if (isAuthRoute) return <>{children}</>;

  if (isRoot) {
    if (status === "authenticated" && user) return <AppShell>{children}</AppShell>;
    if (status === "error") return <BackendUnavailableScreen />;
    if (status === "loading") return <AuthScreen />;
    return <LandingPage />;
  }

  // Never expose protected pages when the auth check itself failed.
  if (status === "error") return <BackendUnavailableScreen />;
  if (status !== "authenticated" || !user) return <AuthScreen />;

  return <AppShell>{children}</AppShell>;
}

function AuthScreen() {
  // The free-tier backend sleeps when idle; after a few seconds say so instead
  // of showing an anonymous spinner for up to a minute.
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setSlow(true), 3_000);
    return () => window.clearTimeout(timer);
  }, []);

  return (
    <div className="flex min-h-dvh items-center justify-center bg-bg px-6">
      <div className="flex flex-col items-center gap-3 text-center">
        <BrandLoader label={slow ? "Waking up the workspace…" : "Loading GrowthOS…"} />
        {slow ? (
          <p className="max-w-xs text-[11.5px] leading-relaxed text-fg-subtle">
            The free-tier backend sleeps when idle, so the first visit can take up to a minute.
          </p>
        ) : null}
      </div>
    </div>
  );
}

function BackendUnavailableScreen() {
  const { logout } = useAuth();
  const router = useRouter();
  const [signingOut, setSigningOut] = useState(false);

  async function signOut() {
    if (signingOut) return;
    setSigningOut(true);
    try {
      await logout();
      router.replace("/login");
    } finally {
      setSigningOut(false);
    }
  }

  return (
    <div className="flex min-h-dvh items-center justify-center bg-bg px-4 py-10">
      <div role="alert" className="w-full max-w-lg rounded-t-[1.75rem] border border-line-strong bg-bg-raised p-8 text-center">
        <p className="eyebrow text-accent-text">Service unavailable</p>
        <h1 className="mt-3 font-display display-md text-fg">Backend unavailable</h1>
        <p className="mt-3 text-[13px] leading-relaxed text-fg-muted">
          Couldn&apos;t load the workspace. The service did not respond, so no company data is shown. Your saved data is
          unchanged.
        </p>
        <div className="mt-6 flex flex-wrap justify-center gap-2">
          <Button variant="primary" onClick={() => window.location.reload()}>
            Retry
          </Button>
          <Button variant="secondary" disabled={signingOut} onClick={() => void signOut()}>
            {signingOut ? "Signing out…" : "Sign out"}
          </Button>
        </div>
      </div>
    </div>
  );
}
