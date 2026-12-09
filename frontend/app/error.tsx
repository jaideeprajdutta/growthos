"use client";

import { useEffect } from "react";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";

/**
 * Route-level error boundary. It deliberately shows no exception text to the
 * user; the digest (when present) is the only correlation detail.
 */
export default function AppError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error("Unhandled UI error", error);
  }, [error]);

  return (
    <div className="mx-auto w-full max-w-2xl py-16">
      <EmptyState
        title="Something went wrong"
        description={
          error.digest
            ? `The page hit an unexpected error. Your saved data is safe. Reference: ${error.digest}`
            : "The page hit an unexpected error. Your saved data is safe."
        }
        action={<Button variant="primary" onClick={reset}>Try again</Button>}
      />
    </div>
  );
}
