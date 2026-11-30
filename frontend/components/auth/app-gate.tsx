"use client";

import { useEffect, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { sanitizeNext } from "@/components/auth/auth-form";
import { useAuth } from "@/components/auth/auth-provider";
import { AppShell } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";

const PUBLIC_ROUTES = new Set(["/login", "/register"]);

export function AppGate({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { status, user } = useAuth();
  const isPublic = PUBLIC_ROUTES.has(pathname);

  useEffect(() => {
    if (isPublic && status === "authenticated") {
      // Read the query string in the effect so this gate stays compatible with prerendering.
      const next = sanitizeNext(new URLSearchParams(window.location.search).get("next"));
      router.replace(next);
      return;
    }
    if (!isPublic && status === "unauthenticated") {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [isPublic, pathname, router, status]);

  if (isPublic) return <>{children}</>;
  // Never expose protected pages when the auth check itself failed.
  if (status === "error") return <BackendUnavailableScreen />;
  if (status !== "authenticated" || !user) return <AuthScreen />;

  return <AppShell>{children}</AppShell>;
}

function AuthScreen() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-bg px-6">
      <div className="flex flex-col items-center gap-3 text-center">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-line border-t-accent" aria-hidden="true" />
        <p className="text-sm text-fg-muted">Loading GrowthOS…</p>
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
    <div className="flex min-h-screen items-center justify-center bg-bg px-6">
      <div role="alert" className="w-full max-w-md rounded-xl border border-line bg-bg p-8 text-center shadow-sm">
        <h1 className="text-lg font-semibold text-fg">Backend unavailable</h1>
        <p className="mt-2 text-sm text-fg-muted">
          Couldn&apos;t load the workspace. The service did not respond, so no company data is shown. Your saved data is unchanged.
        </p>
        <div className="mt-6 flex flex-wrap justify-center gap-2">
          <Button variant="primary" onClick={() => window.location.reload()}>Retry</Button>
          <Button variant="secondary" disabled={signingOut} onClick={() => void signOut()}>
            {signingOut ? "Signing out…" : "Sign out"}
          </Button>
        </div>
      </div>
    </div>
  );
}
