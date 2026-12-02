"use client";

import { Checkbox } from "@/components/ui/checkbox";
import type { Evidence } from "@/types";

interface EvidencePickerProps {
  evidence: Evidence[];
  selected: string[];
  onChange: (ids: string[]) => void;
}

/** Attaches existing, company-scoped evidence to a note, measurement or review. */
export function EvidencePicker({ evidence, selected, onChange }: EvidencePickerProps) {
  if (evidence.length === 0) {
    return <p className="text-xs text-fg-muted">No research evidence recorded for this company yet.</p>;
  }

  return (
    <div className="thin-scroll max-h-44 divide-y divide-line overflow-y-auto rounded-md border border-line bg-bg-raised">
      {evidence.map((item) => {
        const checked = selected.includes(item.id);
        return (
          <div key={item.id} className="px-3 py-2.5 transition-colors hover:bg-bg-muted/40">
            <Checkbox
              id={`evidence-${item.id}`}
              label={`${item.sourceTitle || item.sourceUrl}${item.extractedStatement ? ` — ${item.extractedStatement.slice(0, 90)}` : ""}`}
              checked={checked}
              onChange={(next) =>
                onChange(next ? [...selected, item.id] : selected.filter((id) => id !== item.id))
              }
            />
          </div>
        );
      })}
    </div>
  );
}
