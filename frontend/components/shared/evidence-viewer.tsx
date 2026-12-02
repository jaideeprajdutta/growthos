"use client";

import type { Evidence } from "@/types";

function classificationLabel(classification: string): string {
  switch (classification) {
    case "observed": return "Observed";
    case "company_provided": return "Company-provided";
    case "third_party": return "Third-party reported";
    case "inferred": return "Inferred";
    case "unverified": return "Unverified";
    case "contradictory": return "Contradictory";
    default: return classification || "Unknown";
  }
}

/** Traceable evidence records — source, excerpt, dimension, classification and date. */
export function EvidenceViewer({ evidence, title = "Supporting evidence" }: { evidence: Evidence[]; title?: string }) {
  if (evidence.length === 0) return null;
  return (
    <section aria-label={title} className="space-y-3">
      <div className="flex items-baseline justify-between gap-2 border-b border-line pb-2">
        <h4 className="font-display text-lg leading-tight text-fg">{title}</h4>
        <p className="meta">{evidence.length} record{evidence.length === 1 ? "" : "s"}</p>
      </div>
      <ul className="divide-y divide-line border-y border-line">
        {evidence.map((item) => (
          <li key={item.id} className="space-y-1.5 py-3 first:pt-3 last:pb-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <a href={item.sourceUrl} target="_blank" rel="noreferrer" className="max-w-full truncate text-[13px] font-medium text-fg transition-colors hover:text-accent">
                {item.sourceTitle || item.sourceUrl}
              </a>
              <span className="shrink-0 rounded-sm border border-line bg-bg-muted px-1.5 py-0.5 font-mono text-[10px] text-fg-muted">{item.dimension}</span>
            </div>
            <div className="flex flex-wrap gap-x-3 gap-y-1 font-mono text-[10px] uppercase tracking-[0.04em] text-fg-subtle">
              <span>{classificationLabel(item.classification)}</span>
              <span>{item.observationDate || item.collectedAt.slice(0, 10)}</span>
              <span>{item.verificationStatus.replace(/_/g, " ")}</span>
            </div>
            {item.extractedStatement && <p className="text-sm leading-relaxed text-fg">{item.extractedStatement}</p>}
            {item.supportingExcerpt && (
              <p className="max-h-24 overflow-y-auto whitespace-pre-wrap text-xs leading-relaxed text-fg-muted thin-scroll">{item.supportingExcerpt}</p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
