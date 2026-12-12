"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowUpRight, Building2, Search, Trash2 } from "lucide-react";
import { useApi } from "@/hooks/use-api";
import { growthosApi } from "@/lib/api";
import { Badge, type BadgeColor } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/layout/page-header";
import { useToast } from "@/components/ui/toast";
import type { Company, CompanyBusinessModel } from "@/types";

const BUSINESS_MODEL_LABELS: Record<CompanyBusinessModel, string> = {
  saas: "SaaS",
  ecommerce: "E-commerce",
  agency: "Digital agency",
  services: "Online services",
  other: "Other",
};

const BUSINESS_MODEL_COLORS: Record<CompanyBusinessModel, BadgeColor> = {
  saas: "blue",
  ecommerce: "amber",
  agency: "green",
  services: "default",
  other: "default",
};

export default function CompaniesPage() {
  const [refreshKey, setRefreshKey] = useState(0);
  const { data: companies, loading, error } = useApi<Company[]>(() => growthosApi.listCompanies(), `companies-${refreshKey}`);
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [deleteTargetId, setDeleteTargetId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const toast = useToast();

  const filtered = (companies ?? []).filter(
    (company) =>
      company.name.toLowerCase().includes(search.toLowerCase()) ||
      (company.website || "").toLowerCase().includes(search.toLowerCase())
  );

  const selectActive = async (company: Company) => {
    const previous = selectedId ?? companies?.find((item) => item.isActive)?.id ?? null;
    setSelectedId(company.id);
    try {
      await growthosApi.updateCompany(company.id, { isActive: true });
      if (previous && previous !== company.id) {
        await growthosApi.updateCompany(previous, { isActive: false });
      }
      toast.success("Active company", `${company.name} is now the active company.`);
      setRefreshKey((key) => key + 1);
      window.dispatchEvent(new Event("growthos:companies-changed"));
    } catch (err) {
      setSelectedId(null);
      toast.error(err instanceof Error ? err.message : "Failed to select the active company.");
    }
  };

  const deleteCompany = async () => {
    if (!deleteTargetId) return;
    setDeleting(true);
    try {
      await growthosApi.deleteCompany(deleteTargetId);
      toast.success("Company deleted", "Removed from the workspace.");
      setSelectedId((current) => (current === deleteTargetId ? null : current));
      setDeleteTargetId(null);
      setRefreshKey((key) => key + 1);
      window.dispatchEvent(new Event("growthos:companies-changed"));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to delete the company.");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <>
      <PageHeader
        title="Companies"
        eyebrow="Workspace"
        description="The companies that make up your GrowthOS workspace. The active company drives every workflow screen."
        actions={
          <Link href="/companies/onboarding">
            <Button variant="primary">Add a company</Button>
          </Link>
        }
      />

      <div className="mb-5 flex flex-wrap items-center gap-3">
        <Input
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Search companies"
          aria-label="Search companies"
          className="max-w-sm"
          startIcon={<Search className="h-4 w-4" />}
        />
        {!loading && !error ? (
          <p className="meta">
            {filtered.length} of {companies?.length ?? 0} compan{(companies?.length ?? 0) === 1 ? "y" : "ies"}
          </p>
        ) : null}
      </div>

      {loading ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {[1, 2, 3, 4, 5, 6].map((index) => (
            <Card key={index} className="p-4">
              <div className="flex items-start gap-3">
                <Skeleton className="h-9 w-9 shrink-0" />
                <div className="w-full space-y-2">
                  <Skeleton className="h-4 w-40" />
                  <Skeleton className="h-3 w-32" />
                </div>
              </div>
              <Skeleton className="mt-4 h-3 w-24" />
            </Card>
          ))}
        </div>
      ) : error ? (
        <EmptyState title="Couldn't load companies" description={error} />
      ) : search && filtered.length === 0 ? (
        <EmptyState title="No companies match your search" description={`No companies named or linked to "${search}" in this workspace.`} />
      ) : companies?.length === 0 ? (
        <EmptyState
          title="No companies yet"
          description="Add a company to start the GrowthOS workflow: Research → Diagnose → Prioritise → Experiment → Execute → Measure → Learn."
          action={
            <Link href="/companies/onboarding">
              <Button variant="primary">Add a company</Button>
            </Link>
          }
        />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {filtered.map((company) => (
            <CompanyCard
              key={company.id}
              company={company}
              isSelected={selectedId ? selectedId === company.id : company.isActive}
              onSelect={() => void selectActive(company)}
              onDelete={() => setDeleteTargetId(company.id)}
            />
          ))}
        </div>
      )}

      <Dialog
        open={Boolean(deleteTargetId)}
        onClose={() => setDeleteTargetId(null)}
        title="Delete company"
        description={`Delete ${companies?.find((company) => company.id === deleteTargetId)?.name ?? "this company"} and its profile, objectives and history? This cannot be undone.`}
      >
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setDeleteTargetId(null)} disabled={deleting}>
            Cancel
          </Button>
          <Button variant="destructive" onClick={() => void deleteCompany()} disabled={deleting}>
            {deleting ? "Deleting…" : "Delete"}
          </Button>
        </div>
      </Dialog>
    </>
  );
}

function CompanyCard({
  company,
  isSelected,
  onSelect,
  onDelete,
}: {
  company: Company;
  isSelected: boolean;
  onSelect: () => void;
  onDelete: () => void;
}) {
  const initial = company.name.trim().charAt(0).toUpperCase() || "C";
  return (
    <Card
      className={`group flex flex-col gap-4 p-4 motion-lift ${
        isSelected ? "border-accent/40 bg-accent-soft/25" : "hover:border-line-strong"
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <span
            className={`flex h-10 w-10 shrink-0 items-center justify-center font-display text-xl leading-none ${
              isSelected ? "bg-logo-red text-cream" : "bg-bg-muted text-fg-muted"
            }`}
            aria-hidden="true"
          >
            {initial}
          </span>
          <div className="min-w-0">
            <h3 className="truncate text-sm font-semibold text-fg">{company.name}</h3>
            {company.website ? (
              <a
                href={company.website}
                target="_blank"
                rel="noreferrer"
                className="mt-0.5 block max-w-full truncate font-mono text-[11px] text-fg-subtle transition-colors hover:text-accent"
              >
                {company.website}
              </a>
            ) : (
              <p className="mt-0.5 text-[11px] text-fg-subtle">No website recorded</p>
            )}
          </div>
        </div>
        <label className="flex shrink-0 cursor-pointer items-center gap-2 text-[11px] text-fg-muted">
          <input
            type="radio"
            aria-label={`Select ${company.name} as the active company`}
            checked={isSelected}
            onChange={onSelect}
            className="h-4 w-4 accent-accent"
          />
          <span className="sr-only">Active</span>
        </label>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        <Badge color={BUSINESS_MODEL_COLORS[company.businessModel]}>{BUSINESS_MODEL_LABELS[company.businessModel]}</Badge>
        <Badge color={isSelected ? "blue" : "default"}>{isSelected ? "Active" : "Not active"}</Badge>
        {company.industry ? <Badge className="max-w-full whitespace-normal break-words">{company.industry}</Badge> : null}
      </div>

      <div className="mt-auto flex items-center justify-between gap-2 border-t border-line pt-3">
        <Link
          href={`/companies/${company.id}`}
          aria-label={`Open ${company.name}`}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-fg-muted transition-colors hover:text-accent"
        >
          <Building2 className="h-3.5 w-3.5" aria-hidden="true" />
          Company profile
          <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
        </Link>
        <button
          type="button"
          aria-label={`Delete ${company.name}`}
          onClick={onDelete}
          className="rounded-md p-1.5 text-fg-subtle transition-colors hover:bg-destructive-soft hover:text-destructive"
        >
          <Trash2 className="h-4 w-4" />
        </button>
      </div>
    </Card>
  );
}
