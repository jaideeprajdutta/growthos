"use client";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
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
} from "lucide-react";
import { useAuth } from "@/components/auth/auth-provider";
import { FeedbackDialog } from "@/components/feedback/feedback-dialog";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useToast } from "@/components/ui/toast";
import { ApiError, growthosApi } from "@/lib/api";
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

function CompanySelect({
  companies,
  value,
  busy,
  onChange,
  tone = "paper",
  className,
}: {
  companies: Company[] | null;
  value: string;
  busy: boolean;
  onChange: (id: string) => void;
  tone?: "paper" | "ink";
  className?: string;
}) {
  return (
    <select
      aria-label="Select company"
      aria-busy={busy}
      value={value}
      onChange={(event) => onChange(event.target.value)}
      disabled={busy}
      className={cn(
        "w-full cursor-pointer truncate rounded-md border px-2.5 py-1.5 text-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/35 disabled:opacity-60",
        tone === "ink"
          ? "border-line-ink bg-bg-ink text-fg-on-ink"
          : "border-line-strong bg-bg-raised text-fg",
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
      if (!id) return;
      setCompanyBusy(true);
      try {
        await growthosApi.updateCompany(id, { isActive: true });
        await refreshCompanies();
      } catch (error) {
        const message = describeApiError(error);
        setBackendError(message);
        toast.error("Couldn't activate that company", message);
      } finally {
        setCompanyBusy(false);
        setMobileMenuOpen(false);
        router.push(`/companies/${id}`);
      }
    },
    [refreshCompanies, router, toast]
  );

  const handleLogout = useCallback(async () => {
    await logout();
    toast.success("Signed out.");
    router.replace("/login");
  }, [logout, router, toast]);

  return (
    <div className="flex min-h-screen bg-bg text-fg">
      <Suspense fallback={null}>
        <MobileMenu
          open={mobileMenuOpen}
          onClose={() => setMobileMenuOpen(false)}
          isAdmin={isAdmin}
          companies={companies}
          activeCompanyId={activeCompany?.id ?? ""}
          companyBusy={companyBusy}
          onSelectCompany={(id) => void selectCompany(id)}
          onFeedback={() => setFeedbackOpen(true)}
        />
      </Suspense>

      <aside
        aria-label="Main navigation"
        className={cn(
          "sticky top-0 hidden h-screen shrink-0 flex-col border-r border-line-ink bg-bg-ink text-fg-on-ink transition-[width] duration-200 md:flex",
          collapsed ? "w-[4.5rem]" : "w-64"
        )}
      >
        <div className={cn("flex h-16 items-center border-b border-line-ink", collapsed ? "justify-center px-2" : "px-4")}>
          <Link href="/" className="flex min-w-0 items-center gap-2.5" aria-label="GrowthOS home">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-[5px] bg-accent font-display text-base leading-none text-on-accent">
              G
            </span>
            {!collapsed ? (
              <span className="truncate font-display text-[1.15rem] tracking-tight text-fg-on-ink">GrowthOS</span>
            ) : null}
          </Link>
          {!collapsed ? (
            <button
              type="button"
              aria-label="Collapse sidebar"
              onClick={() => setCollapsed(true)}
              className="ml-auto rounded-md p-1.5 text-fg-on-ink-muted transition-colors hover:bg-bg-ink-raised hover:text-fg-on-ink"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
          ) : null}
        </div>

        <div className="thin-scroll flex-1 overflow-y-auto py-4">
          <Suspense fallback={null}>
            <SidebarNav collapsed={collapsed} isAdmin={isAdmin} />
          </Suspense>
        </div>

        <div className={cn("border-t border-line-ink p-3", collapsed && "flex flex-col items-center gap-3")}>
          {!collapsed ? (
            <div className="rounded-md border border-line-ink bg-bg-ink-raised p-2.5">
              <p className="eyebrow mb-1.5 text-fg-on-ink-muted">Active company</p>
              <CompanySelect
                companies={companies}
                value={activeCompany?.id ?? ""}
                busy={companyBusy}
                onChange={(id) => void selectCompany(id)}
                tone="ink"
              />
              {companies && companies.length === 0 && !backendError ? (
                <Link
                  href="/companies/onboarding"
                  className="mt-2 flex w-full items-center justify-center gap-1.5 rounded-md border border-dashed border-line-ink py-1.5 text-[11px] text-fg-on-ink-muted transition-colors hover:text-fg-on-ink"
                >
                  <Plus className="h-3 w-3" /> Add a company
                </Link>
              ) : null}
            </div>
          ) : (
            <button
              type="button"
              aria-label="Expand sidebar"
              onClick={() => setCollapsed(false)}
              className="rounded-md p-2 text-fg-on-ink-muted transition-colors hover:bg-bg-ink-raised hover:text-fg-on-ink"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          )}
          {!collapsed ? (
            <div className="mt-3 flex items-center gap-2.5 px-1">
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-line-ink bg-bg-ink-raised font-mono text-[10px] text-fg-on-ink">
                {initials(user?.displayName ?? user?.email ?? "GrowthOS")}
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-xs font-medium text-fg-on-ink">{user?.displayName ?? user?.email}</p>
                <p className="truncate text-[10px] text-fg-on-ink-muted">{user?.email}</p>
              </div>
            </div>
          ) : null}
        </div>
      </aside>

      <div className="flex min-h-screen min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-2 border-b border-line bg-bg/85 px-4 backdrop-blur-md sm:px-6">
          <button
            type="button"
            aria-label="Open menu"
            onClick={() => setMobileMenuOpen(true)}
            className="-ml-1 rounded-md p-2 text-fg-muted transition-colors hover:bg-bg-muted hover:text-fg md:hidden"
          >
            <Menu className="h-5 w-5" />
          </button>
          <Link href="/" className="flex items-center gap-2 md:hidden" aria-label="GrowthOS home">
            <span className="flex h-6 w-6 items-center justify-center rounded-[4px] bg-accent font-display text-sm leading-none text-on-accent">
              G
            </span>
            <span className="font-display text-base tracking-tight text-fg">GrowthOS</span>
          </Link>

          <div className="hidden min-w-0 items-center gap-2.5 md:flex">
            <span className="eyebrow">GrowthOS</span>
            <span className="text-line-strong">/</span>
            <span className="truncate text-sm font-medium text-fg">{sectionLabel}</span>
            {activeCompany ? (
              <>
                <span className="text-line-strong">/</span>
                <span className="truncate text-sm text-fg-muted">{activeCompany.name}</span>
              </>
            ) : null}
          </div>

          <div className="ml-auto flex items-center gap-1.5">
            <div className={cn("w-32 min-w-0 sm:w-44", collapsed ? "block" : "md:hidden")}>
              <select
                aria-label="Select company in header"
                aria-busy={companyBusy}
                value={activeCompany?.id ?? ""}
                onChange={(event) => void selectCompany(event.target.value)}
                disabled={companyBusy}
                className="w-full cursor-pointer truncate rounded-md border border-line-strong bg-bg-raised px-2 py-1.5 text-xs text-fg transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/35 disabled:opacity-60"
              >
                <option value="">
                  {companies === null ? "Loading…" : companies.length === 0 ? "No companies" : "Select company"}
                </option>
                {companies?.map((company) => (
                  <option key={company.id} value={company.id}>
                    {company.name}
                  </option>
                ))}
              </select>
            </div>
            <button
              type="button"
              aria-label="Send feedback"
              title="Send feedback"
              onClick={() => setFeedbackOpen(true)}
              className="hidden rounded-md p-2 text-fg-muted transition-colors hover:bg-bg-muted hover:text-fg sm:inline-flex"
            >
              <MessageSquare className="h-[18px] w-[18px]" />
            </button>
            <Link
              href="/settings"
              aria-label="Settings"
              className="hidden rounded-md p-2 text-fg-muted transition-colors hover:bg-bg-muted hover:text-fg sm:inline-flex"
            >
              <Settings className="h-[18px] w-[18px]" />
            </Link>
            <span className="mx-1 hidden h-5 w-px bg-line sm:block" aria-hidden="true" />
            <div className="hidden xl:flex">
              <span
                title={user?.displayName ?? user?.email ?? undefined}
                className="flex h-7 w-7 items-center justify-center rounded-full border border-line bg-bg-raised font-mono text-[10px] text-fg-muted"
              >
                {initials(user?.displayName ?? user?.email ?? "GrowthOS")}
              </span>
            </div>
            <button
              type="button"
              aria-label="Sign out"
              title="Sign out"
              onClick={handleLogout}
              className="rounded-md p-2 text-fg-muted transition-colors hover:bg-bg-muted hover:text-fg"
            >
              <LogOut className="h-[18px] w-[18px]" />
            </button>
          </div>
        </header>

        {backendError ? (
          <div
            role="alert"
            className="mx-4 mt-4 flex flex-wrap items-start gap-3 rounded-md border border-destructive/40 bg-destructive-soft px-4 py-3 text-sm text-fg sm:mx-6"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-destructive" aria-hidden="true" />
            <div className="min-w-0 flex-1">
              <p className="font-medium">GrowthOS API unavailable</p>
              <p className="mt-0.5 text-fg-muted">{backendError}</p>
            </div>
            <Button variant="ghost" size="sm" onClick={() => void refreshCompanies()}>
              Retry
            </Button>
          </div>
        ) : null}

        <main className="mx-auto w-full max-w-[1240px] flex-1 px-4 py-6 sm:px-6 sm:py-8 lg:px-8">{children}</main>
      </div>
      <FeedbackDialog open={feedbackOpen} onClose={() => setFeedbackOpen(false)} />
    </div>
  );
}

function MobileMenu({
  open,
  onClose,
  isAdmin,
  companies,
  activeCompanyId,
  companyBusy,
  onSelectCompany,
  onFeedback,
}: {
  open: boolean;
  onClose: () => void;
  isAdmin: boolean;
  companies: Company[] | null;
  activeCompanyId: string;
  companyBusy: boolean;
  onSelectCompany: (id: string) => void;
  onFeedback: () => void;
}) {
  const pathname = usePathname();
  const config = isAdmin ? [...CONFIG_NAV, ADMIN_NAV_ITEM] : CONFIG_NAV;
  const groups = [
    { label: "Workspace", items: WORKSPACE_NAV },
    { label: "Growth loop", items: GROWTH_NAV },
    { label: "Configure", items: config },
  ];

  return (
    <Dialog open={open} onClose={onClose} title="Navigation" className="max-w-sm">
      <div className="rounded-md border border-line bg-bg-muted/50 p-2.5">
        <p className="eyebrow mb-1.5">Active company</p>
        <CompanySelect
          companies={companies}
          value={activeCompanyId}
          busy={companyBusy}
          onChange={onSelectCompany}
        />
      </div>
      <nav className="mt-4 flex flex-col gap-4">
        {groups.map((group) => (
          <div key={group.label}>
            <p className="eyebrow mb-1.5 px-2.5">{group.label}</p>
            <div className="flex flex-col gap-0.5">
              {group.items.map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  className={cn(
                    "flex items-center gap-3 rounded-md px-2.5 py-2.5 text-sm font-medium transition-colors",
                    isActiveRoute(pathname, item.href)
                      ? "bg-accent-soft text-accent"
                      : "text-fg-muted hover:bg-bg-muted hover:text-fg"
                  )}
                  onClick={onClose}
                >
                  <item.icon className="h-[18px] w-[18px]" />
                  <span>{item.label}</span>
                </Link>
              ))}
            </div>
          </div>
        ))}
        <div className="border-t border-line pt-2">
          <button
            type="button"
            onClick={() => {
              onFeedback();
              onClose();
            }}
            className="flex w-full items-center gap-3 rounded-md px-2.5 py-2.5 text-left text-sm font-medium text-fg-muted transition-colors hover:bg-bg-muted hover:text-fg"
          >
            <MessageSquare className="h-[18px] w-[18px]" />
            <span>Send feedback</span>
          </button>
        </div>
      </nav>
    </Dialog>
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
    <nav className={cn("flex flex-col", collapsed ? "gap-1 px-2" : "gap-5 px-3")}>
      {groups.map((group) => (
        <div key={group.label}>
          {!collapsed ? <p className="eyebrow mb-2 px-2 text-fg-on-ink-muted/80">{group.label}</p> : null}
          <div className="flex flex-col gap-0.5">
            {group.items.map((item) => {
              const active = isActiveRoute(pathname, item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  title={collapsed ? item.label : undefined}
                  className={cn(
                    "group relative flex items-center gap-2.5 rounded-md text-[13px] font-medium transition-colors",
                    collapsed ? "justify-center px-0 py-2.5" : "px-2.5 py-2",
                    active
                      ? "bg-bg-ink-raised text-fg-on-ink"
                      : "text-fg-on-ink-muted hover:bg-bg-ink-raised/60 hover:text-fg-on-ink"
                  )}
                >
                  {active ? (
                    <span className="absolute bottom-1.5 left-0 top-1.5 w-0.5 rounded-full bg-accent" aria-hidden="true" />
                  ) : null}
                  <item.icon
                    className={cn(
                      "h-4 w-4 shrink-0 transition-colors",
                      active ? "text-accent" : "text-fg-on-ink-muted group-hover:text-fg-on-ink"
                    )}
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
