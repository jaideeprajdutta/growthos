"use client";

import { Suspense, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  AlertCircle,
  Beaker,
  Building2,
  ChevronLeft,
  ChevronRight,
  Home,
  Lightbulb,
  ListChecks,
  LogOut,
  Menu,
  MessageSquare,
  PlugZap,
  PlayCircle,
  Plus,
  ScanSearch,
  Settings,
  ShieldCheck,
  Stethoscope,
  TrendingUp,
  X,
} from "lucide-react";
import { useAuth } from "@/components/auth/auth-provider";
import { FeedbackDialog } from "@/components/feedback/feedback-dialog";
import { PageTransition } from "@/components/layout/page-transition";
import { Wordmark } from "@/components/shared/wordmark";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { ApiError, growthosApi } from "@/lib/api";
import { motion } from "@/lib/motion";
import { isTopOverlay, registerOverlay, unregisterOverlay, OVERLAY_Z_BASE } from "@/lib/overlay-stack";
import { lockBodyScroll, unlockBodyScroll } from "@/lib/scroll-lock";
import { usePresence } from "@/lib/use-presence";
import { cn } from "@/lib/utils";
import type { Company } from "@/types";

const WORKSPACE_NAV = [
  { href: "/", label: "Overview", icon: Home },
  { href: "/companies", label: "Companies", icon: Building2 },
] as const;

const GROWTH_NAV = [
  { href: "/bi", label: "Business Intelligence", icon: ScanSearch },
  { href: "/diagnosis", label: "Growth Diagnosis", icon: Stethoscope },
  { href: "/opportunities", label: "Opportunities", icon: Lightbulb },
  { href: "/experiments", label: "Experiments", icon: Beaker },
  { href: "/workflow-audit", label: "Workflow Audit", icon: ListChecks },
  { href: "/execution", label: "Execution", icon: PlayCircle },
  { href: "/analytics", label: "Analytics", icon: TrendingUp },
] as const;

const CONFIG_NAV = [
  { href: "/integrations", label: "Integrations", icon: PlugZap },
  { href: "/settings", label: "Settings", icon: Settings },
] as const;

const NAV_ITEMS = [...WORKSPACE_NAV, ...GROWTH_NAV, ...CONFIG_NAV] as const;

const ADMIN_NAV_ITEM = { href: "/admin", label: "Admin", icon: ShieldCheck } as const;
const API_ERROR = "The GrowthOS API is not reachable. Please try again shortly.";

function describeApiError(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = error.message.replace(/^\d+:\s*/, "");
    return detail || API_ERROR;
  }
  return API_ERROR;
}

function isActiveRoute(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(href + "/");
}

function currentNavLabel(pathname: string): string {
  const match = [...NAV_ITEMS, ADMIN_NAV_ITEM].find((item) => isActiveRoute(pathname, item.href));
  return match?.label ?? "Workspace";
}

function initials(value: string): string {
  const parts = value.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "G";
  return (parts[0][0] + (parts[1]?.[0] ?? "")).toUpperCase();
}

function BrandMark({ compact = false }: { compact?: boolean }) {
  return <Wordmark compact={compact} size={compact ? "compact" : "rail"} />;
}

function CompanySelect({
  companies,
  value,
  busy,
  onChange,
  className,
}: {
  companies: Company[] | null;
  value: string;
  busy: boolean;
  onChange: (id: string) => void;
  className?: string;
}) {
  return (
    <span className="relative flex items-center">
      <select
        aria-label="Select company"
        aria-busy={busy}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={busy}
        className={cn(
          "w-full cursor-pointer appearance-none truncate rounded-[0.35rem] border border-line-strong bg-bg-deep py-2 pl-2.5 pr-8 text-[12px] font-medium text-fg transition-colors hover:border-fg/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-50",
          className
        )}
      >
        <option value="">
          {companies === null ? "Loading…" : companies.length === 0 ? "No companies" : "Select a company"}
        </option>
        {companies?.map((company) => (
          <option key={company.id} value={company.id}>
            {company.name}
          </option>
        ))}
      </select>
      <ChevronRight
        className="pointer-events-none absolute right-2 h-3.5 w-3.5 rotate-90 text-fg-subtle"
        aria-hidden="true"
      />
    </span>
  );
}

function SidebarNav({ collapsed, isAdmin }: { collapsed: boolean; isAdmin: boolean }) {
  const pathname = usePathname();
  const groups = [
    { label: "Workspace", items: WORKSPACE_NAV },
    { label: "Growth loop", items: GROWTH_NAV },
    { label: "Configure", items: isAdmin ? [...CONFIG_NAV, ADMIN_NAV_ITEM] : CONFIG_NAV },
  ];

  return (
    <nav className={cn("flex flex-col", collapsed ? "gap-4 px-2" : "gap-6 px-3")}>
      {groups.map((group) => (
        <div key={group.label}>
          {!collapsed ? (
                          <p className="mb-2 px-2.5 text-[9.5px] font-semibold uppercase tracking-[0.19em] text-fg-subtle">
              {group.label}
            </p>
          ) : (
            <span className="mx-auto mb-2 block h-px w-5 bg-line" aria-hidden="true" />
          )}
          <div className="flex flex-col gap-0.5">
            {group.items.map((item) => {
              const active = isActiveRoute(pathname, item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  title={collapsed ? item.label : undefined}
                  aria-label={collapsed ? item.label : undefined}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "group relative flex items-center gap-2.5 rounded-[var(--radius-xs)] text-[11.5px] font-semibold uppercase tracking-[0.055em] motion-colors",
                    collapsed ? "justify-center px-0 py-2.5" : "px-2.5 py-2.5",
                    active
                      ? "bg-fg text-bg"
                      : "text-fg-muted hover:bg-bg-raised hover:text-fg"
                  )}
                >
                  <item.icon
                    className={cn("h-4 w-4 shrink-0", active ? "text-bg" : "text-fg-subtle group-hover:text-fg")}
                    aria-hidden="true"
                  />
                  {!collapsed ? <span className="truncate">{item.label}</span> : null}
                </Link>
              );
            })}
          </div>
        </div>
      ))}
    </nav>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { user, logout } = useAuth();
  const toast = useToast();
  const [companies, setCompanies] = useState<Company[] | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [collapsed, setCollapsed] = useState(() =>
    typeof window === "undefined" ? false : window.localStorage.getItem("growthos:sidebar") === "1"
  );
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [companyBusy, setCompanyBusy] = useState(false);
  const isAdmin = user?.isAdmin === true;
  const sectionLabel = currentNavLabel(pathname ?? "/");

  const fetchCompanies = useCallback(async () => {
    const loaded = await growthosApi.listCompanies();
    setCompanies(loaded);
    setBackendError(null);
    return loaded;
  }, []);

  const refreshCompanies = useCallback(async () => {
    try {
      await fetchCompanies();
    } catch (error) {
      setBackendError(describeApiError(error));
    }
  }, [fetchCompanies]);

  useEffect(() => {
    let cancelled = false;
    growthosApi
      .listCompanies()
      .then((loaded) => {
        if (!cancelled) {
          setCompanies(loaded);
          setBackendError(null);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) setBackendError(describeApiError(error));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const invalidateCompanies = () => {
      void refreshCompanies();
    };
    window.addEventListener("growthos:companies-changed", invalidateCompanies);
    return () => window.removeEventListener("growthos:companies-changed", invalidateCompanies);
  }, [refreshCompanies]);

  useEffect(() => {
    if (typeof window !== "undefined") {
      window.localStorage.setItem("growthos:sidebar", collapsed ? "1" : "0");
    }
  }, [collapsed]);

  const activeCompany = useMemo(
    () => companies?.find((company) => company.isActive) ?? companies?.[0] ?? null,
    [companies]
  );

  const selectCompany = useCallback(
    async (id: string) => {
      if (!id || id === activeCompany?.id) {
        setMobileMenuOpen(false);
        return;
      }
      setCompanyBusy(true);
      try {
        // Deactivate the previous company first so the workspace never shows two active rows.
        if (activeCompany && activeCompany.id !== id) {
          await growthosApi.updateCompany(activeCompany.id, { isActive: false });
        }
        await growthosApi.updateCompany(id, { isActive: true });
        await refreshCompanies();
        window.dispatchEvent(new Event("growthos:companies-changed"));
        setMobileMenuOpen(false);
        router.push(`/companies/${id}`);
      } catch (error) {
        const message = describeApiError(error);
        setBackendError(message);
        toast.error("Couldn't activate that company", message);
      } finally {
        setCompanyBusy(false);
      }
    },
    [activeCompany, refreshCompanies, router, toast]
  );

  const handleLogout = useCallback(async () => {
    await logout();
    toast.success("Signed out.");
    router.replace("/login");
  }, [logout, router, toast]);

  return (
    <div className="flex min-h-dvh bg-bg text-fg">
      <MobileNav
        open={mobileMenuOpen}
        onClose={() => setMobileMenuOpen(false)}
        isAdmin={isAdmin}
        companies={companies}
        activeCompanyId={activeCompany?.id ?? ""}
        companyBusy={companyBusy}
        onSelectCompany={(id) => void selectCompany(id)}
        onFeedback={() => {
          setFeedbackOpen(true);
          setMobileMenuOpen(false);
        }}
        onLogout={() => void handleLogout()}
        userName={user?.displayName ?? user?.email ?? "GrowthOS"}
        userEmail={user?.email ?? ""}
      />

      {/* Desktop navigation: soot rail, red mark, cream reading type. */}
      <aside
        aria-label="Main navigation"
        className={cn(
          "sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-line bg-bg-deep transition-[width] duration-[var(--motion-base)] ease-[var(--motion-ease)] lg:flex",
          collapsed ? "w-[4.75rem]" : "w-[17rem]"
        )}
      >
        <div
          className={cn(
            "flex h-16 shrink-0 items-center border-b border-line",
            collapsed ? "justify-center px-2" : "px-5"
          )}
        >
          <Link href="/" aria-label="GrowthOS home" className="min-w-0">
            <BrandMark compact={collapsed} />
          </Link>
          {!collapsed ? (
            <button
              type="button"
              aria-label="Collapse sidebar"
              onClick={() => setCollapsed(true)}
              className="ml-auto flex h-8 w-8 items-center justify-center rounded-[0.3rem] text-fg-subtle transition-colors hover:bg-bg-raised hover:text-fg"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
          ) : null}
        </div>

        <div className="thin-scroll flex-1 overflow-y-auto py-5">
          <Suspense fallback={null}>
            <SidebarNav collapsed={collapsed} isAdmin={isAdmin} />
          </Suspense>
        </div>

        <div className={cn("shrink-0 border-t border-line", collapsed ? "px-2 py-3" : "px-3 py-4")}>
          {!collapsed ? (
            <div className="mb-3">
              <p className="mb-1.5 px-2.5 text-[9.5px] font-semibold uppercase tracking-[0.19em] text-fg-subtle">
                Active company
              </p>
              <CompanySelect
                companies={companies}
                value={activeCompany?.id ?? ""}
                busy={companyBusy}
                onChange={(id) => void selectCompany(id)}
              />
              {companies && companies.length === 0 && !backendError ? (
                <Link
                  href="/companies/onboarding"
                  className="mt-2 flex w-full items-center justify-center gap-1.5 rounded-[0.3rem] border border-dashed border-line-strong py-2 text-[10px] font-semibold uppercase tracking-[0.1em] text-fg-muted transition-colors hover:border-accent hover:text-fg"
                >
                  <Plus className="h-3 w-3" aria-hidden="true" /> Add a company
                </Link>
              ) : null}
            </div>
          ) : (
            <button
              type="button"
              aria-label="Expand sidebar"
              onClick={() => setCollapsed(false)}
              className="mb-3 flex h-9 w-full items-center justify-center rounded-[0.3rem] text-fg-subtle transition-colors hover:bg-bg-raised hover:text-fg"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          )}

          <div className={cn("flex items-center gap-2.5", collapsed && "justify-center")}>
            <span
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line-strong bg-bg-raised text-[10px] font-semibold text-fg"
              aria-hidden="true"
            >
              {initials(user?.displayName ?? user?.email ?? "GrowthOS")}
            </span>
            {!collapsed ? (
              <div className="min-w-0 flex-1">
                <p className="truncate text-[12px] font-semibold text-fg">{user?.displayName ?? user?.email}</p>
                <p className="truncate text-[10.5px] text-fg-subtle">{user?.email}</p>
              </div>
            ) : null}
          </div>
        </div>
      </aside>

      <div className="flex min-h-dvh min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center gap-3 border-b border-line bg-bg px-4 sm:px-6 lg:px-10">
          <button
            type="button"
            aria-label="Open menu"
            aria-expanded={mobileMenuOpen}
            onClick={() => setMobileMenuOpen(true)}
            className="-ml-1.5 flex h-10 w-10 items-center justify-center rounded-[0.35rem] text-fg transition-colors hover:bg-bg-raised lg:hidden"
          >
            <Menu className="h-5 w-5" />
          </button>
          <Link href="/" className="-m-2 p-2 lg:hidden" aria-label="GrowthOS home">
            <BrandMark compact />
          </Link>

          <div className="hidden min-w-0 items-center gap-2.5 lg:flex">
            <span className="text-[9.5px] font-semibold uppercase tracking-[0.19em] text-fg-subtle">Workspace</span>
            <span className="text-line-strong" aria-hidden="true">
              /
            </span>
            <span className="truncate text-[12px] font-semibold uppercase tracking-[0.06em] text-fg">
              {sectionLabel}
            </span>
            {activeCompany ? (
              <>
                <span className="text-line-strong" aria-hidden="true">
                  /
                </span>
                <span className="truncate text-[12px] text-fg-muted">{activeCompany.name}</span>
              </>
            ) : null}
          </div>

          <div className="ml-auto flex items-center gap-1.5">
            <div className={cn("min-w-0 flex-1 sm:w-48 sm:flex-none lg:w-44", collapsed ? "block" : "block lg:hidden")}>
              <CompanySelect
                companies={companies}
                value={activeCompany?.id ?? ""}
                busy={companyBusy}
                onChange={(id) => void selectCompany(id)}
              />
            </div>
            <button
              type="button"
              aria-label="Send feedback"
              title="Send feedback"
              onClick={() => setFeedbackOpen(true)}
              className="hidden h-9 w-9 items-center justify-center rounded-[0.35rem] text-fg-muted transition-colors hover:bg-bg-raised hover:text-fg sm:inline-flex"
            >
              <MessageSquare className="h-[17px] w-[17px]" />
            </button>
            <Link
              href="/settings"
              aria-label="Settings"
              className="hidden h-9 w-9 items-center justify-center rounded-[0.35rem] text-fg-muted transition-colors hover:bg-bg-raised hover:text-fg sm:inline-flex"
            >
              <Settings className="h-[17px] w-[17px]" />
            </Link>
            <span className="mx-0.5 hidden h-5 w-px bg-line sm:block" aria-hidden="true" />
            <button
              type="button"
              aria-label="Sign out"
              title="Sign out"
              onClick={() => void handleLogout()}
              className="flex h-9 w-9 items-center justify-center rounded-[0.35rem] text-fg-muted transition-colors hover:bg-bg-raised hover:text-fg"
            >
              <LogOut className="h-[17px] w-[17px]" />
            </button>
          </div>
        </header>

        {backendError ? (
          <div
            role="alert"
            className="mx-4 mt-4 flex flex-wrap items-start gap-3 border border-destructive/40 bg-destructive-soft px-4 py-3 text-sm sm:mx-6 lg:mx-10"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-destructive" aria-hidden="true" />
            <div className="min-w-0 flex-1">
              <p className="text-[11px] font-semibold uppercase tracking-[0.1em] text-fg">GrowthOS API unavailable</p>
              <p className="mt-1 text-[13px] text-fg-muted">{backendError}</p>
            </div>
            <Button variant="ghost" size="sm" onClick={() => void refreshCompanies()}>
              Retry
            </Button>
          </div>
        ) : null}

        <main className="w-full flex-1 px-4 pb-16 pt-6 sm:px-6 sm:pt-8 lg:px-10 lg:pt-10">
          <div className="mx-auto w-full max-w-[1560px]">
            <PageTransition>{children}</PageTransition>
          </div>
        </main>

        <footer className="border-t border-line px-4 py-5 sm:px-6 lg:px-10">
          <div className="mx-auto flex w-full max-w-[1560px] flex-wrap items-center justify-between gap-2">
            <p className="text-[9.5px] font-semibold uppercase tracking-[0.19em] text-fg-subtle">
              GrowthOS · Evidence-led growth operations
            </p>
            <p className="meta">Research → Diagnose → Prioritise → Experiment → Execute → Measure → Learn</p>
          </div>
        </footer>
      </div>

      <FeedbackDialog open={feedbackOpen} onClose={() => setFeedbackOpen(false)} />
    </div>
  );
}

function MobileNav({
  open,
  onClose,
  isAdmin,
  companies,
  activeCompanyId,
  companyBusy,
  onSelectCompany,
  onFeedback,
  onLogout,
  userName,
  userEmail,
}: {
  open: boolean;
  onClose: () => void;
  isAdmin: boolean;
  companies: Company[] | null;
  activeCompanyId: string;
  companyBusy: boolean;
  onSelectCompany: (id: string) => void;
  onFeedback: () => void;
  onLogout: () => void;
  userName: string;
  userEmail: string;
}) {
  const pathname = usePathname();
  const id = useId();
  const closeRef = useRef<HTMLButtonElement>(null);
  const onCloseRef = useRef(onClose);
  const { present, exiting } = usePresence(open);
  const groups = [
    { label: "Workspace", items: WORKSPACE_NAV },
    { label: "Growth loop", items: GROWTH_NAV },
    { label: "Configure", items: isAdmin ? [...CONFIG_NAV, ADMIN_NAV_ITEM] : CONFIG_NAV },
  ];

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open) return;
    registerOverlay(id);
    lockBodyScroll();
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    closeRef.current?.focus();

    const panel = closeRef.current?.closest<HTMLElement>('[role="dialog"]');
    const selector =
      'a[href], button:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

    const onKeyDown = (event: KeyboardEvent) => {
      if (!isTopOverlay(id)) return;
      if (event.key === "Escape") {
        onCloseRef.current();
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = Array.from(panel?.querySelectorAll<HTMLElement>(selector) ?? []);
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      unlockBodyScroll();
      unregisterOverlay(id);
      window.removeEventListener("keydown", onKeyDown);
      previousFocus?.focus();
    };
  }, [open, id]);

  if (!present) return null;

  return (
    <div style={{ zIndex: OVERLAY_Z_BASE }} className="fixed inset-0 z-50 lg:hidden">
      <div
        className={cn("absolute inset-0 bg-black/80", exiting ? motion.backdropExit : motion.backdrop)}
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Navigation"
        aria-hidden={exiting || undefined}
        className={cn(
          "absolute inset-y-0 left-0 flex w-[88vw] max-w-[21.5rem] flex-col border-r border-line-strong bg-bg-deep",
          exiting ? cn(motion.drawerExit, "pointer-events-none") : motion.drawer
        )}
      >
        <div className="flex h-16 shrink-0 items-center justify-between border-b border-line px-4">
          <Link href="/" onClick={onClose} aria-label="GrowthOS home">
            <BrandMark />
          </Link>
          <button
            ref={closeRef}
            type="button"
            aria-label="Close navigation"
            onClick={onClose}
            className="flex h-10 w-10 items-center justify-center rounded-[0.35rem] border border-line-strong text-fg transition-colors hover:bg-bg-raised"
          >
            <X className="h-4.5 w-4.5" />
          </button>
        </div>

        <div className="thin-scroll flex-1 overflow-y-auto px-4 py-5">
          <div className="mb-5">
            <p className="mb-1.5 text-[9.5px] font-semibold uppercase tracking-[0.19em] text-fg-subtle">
              Active company
            </p>
            <CompanySelect
              companies={companies}
              value={activeCompanyId}
              busy={companyBusy}
              onChange={onSelectCompany}
            />
            {companies && companies.length === 0 ? (
              <Link
                href="/companies/onboarding"
                onClick={onClose}
                className="mt-2 flex w-full items-center justify-center gap-1.5 rounded-[0.3rem] border border-dashed border-line-strong py-2 text-[10px] font-semibold uppercase tracking-[0.1em] text-fg-muted"
              >
                <Plus className="h-3 w-3" aria-hidden="true" /> Add a company
              </Link>
            ) : null}
          </div>

          <nav aria-label="Mobile navigation" className="flex flex-col gap-5">
            {groups.map((group) => (
              <div key={group.label}>
                <p className="mb-1.5 px-2.5 text-[9.5px] font-semibold uppercase tracking-[0.19em] text-fg-subtle">
                  {group.label}
                </p>
                <div className="flex flex-col gap-0.5">
                  {group.items.map((item) => {
                    const active = isActiveRoute(pathname, item.href);
                    return (
                      <Link
                        key={item.href}
                        href={item.href}
                        aria-current={active ? "page" : undefined}
                        onClick={onClose}
                        className={cn(
                          "flex min-h-11 items-center gap-3 rounded-[var(--radius-xs)] px-2.5 text-[12px] font-semibold uppercase tracking-[0.055em] motion-colors",
                          active ? "bg-fg text-bg" : "text-fg-muted hover:bg-bg-raised hover:text-fg"
                        )}
                      >
                        <item.icon
                          className={cn("h-4 w-4", active ? "text-bg" : "text-fg-subtle")}
                          aria-hidden="true"
                        />
                        <span>{item.label}</span>
                      </Link>
                    );
                  })}
                </div>
              </div>
            ))}
          </nav>
        </div>

        <div className="shrink-0 border-t border-line px-4 py-4">
          <button
            type="button"
            onClick={onFeedback}
            className="flex min-h-11 w-full items-center gap-3 rounded-[0.3rem] px-2.5 text-left text-[12px] font-semibold uppercase tracking-[0.055em] text-fg-muted transition-colors hover:bg-bg-raised hover:text-fg"
          >
            <MessageSquare className="h-4 w-4 text-fg-subtle" aria-hidden="true" />
            Send feedback
          </button>
          <div className="mt-3 flex items-center gap-2.5 border-t border-line pt-3">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line-strong text-[10px] font-semibold text-fg">
              {initials(userName)}
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-[12px] font-semibold text-fg">{userName}</p>
              <p className="truncate text-[10.5px] text-fg-subtle">{userEmail}</p>
            </div>
            <button
              type="button"
              aria-label="Sign out"
              onClick={onLogout}
              className="flex h-9 w-9 items-center justify-center rounded-[0.3rem] text-fg-muted transition-colors hover:bg-bg-raised hover:text-fg"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
