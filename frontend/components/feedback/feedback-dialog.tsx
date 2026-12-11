"use client";

import { useState, type FormEvent } from "react";
import { AlertCircle, CheckCircle2, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, growthosApi } from "@/lib/api";
import { FEEDBACK_CATEGORIES, feedbackSchema } from "@/lib/validation";
import type { FeedbackCategory } from "@/types";

interface FeedbackDialogProps {
  open: boolean;
  onClose: () => void;
}

interface FieldErrors {
  category?: string;
  message?: string;
  context?: string;
  rating?: string;
}

const CATEGORY_LABELS: Record<FeedbackCategory, string> = {
  general: "General feedback",
  bug: "Something is broken",
  feature: "Feature request",
};

const CONTROL_CLASS =
  "w-full rounded-md border border-line-strong bg-bg-raised px-3 py-2 text-sm text-fg transition-colors placeholder:text-fg-subtle focus:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/20 disabled:opacity-60";

function FieldError({ id, children }: { id: string; children?: string }) {
  if (!children) return null;
  return (
    <p id={id} role="alert" className="mt-1 text-xs text-destructive">
      {children}
    </p>
  );
}

/** In-product feedback, stored against the signed-in user's workspace. */
export function FeedbackDialog({ open, onClose }: FeedbackDialogProps) {
  const [category, setCategory] = useState<FeedbackCategory>("general");
  const [message, setMessage] = useState("");
  const [context, setContext] = useState("");
  const [rating, setRating] = useState<number | undefined>(undefined);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitted, setSubmitted] = useState(false);

  function resetForm() {
    setCategory("general");
    setMessage("");
    setContext("");
    setRating(undefined);
    setErrors({});
    setSubmitError(null);
    setSubmitting(false);
    setSubmitted(false);
  }

  function handleClose() {
    // A request in flight must finish; dismissing the dialog would reset the
    // form while the submission is still pending.
    if (submitting) return;
    resetForm();
    onClose();
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;

    setSubmitError(null);
    const payload = {
      category,
      message,
      ...(context.trim() ? { context: context.trim() } : {}),
      ...(rating === undefined ? {} : { rating }),
    };
    const parsed = feedbackSchema.safeParse(payload);

    if (!parsed.success) {
      const nextErrors: FieldErrors = {};
      for (const issue of parsed.error.issues) {
        const field = issue.path[0];
        if (field === "message") nextErrors.message = issue.message;
        else if (field === "context") nextErrors.context = "Keep the context under 1000 characters.";
        else if (field === "rating") nextErrors.rating = "Choose a rating between 1 and 5.";
        else nextErrors.category = "Choose a category.";
      }
      setErrors(nextErrors);
      return;
    }

    setErrors({});
    setSubmitting(true);
    try {
      await growthosApi.submitFeedback(parsed.data);
      setSubmitted(true);
    } catch (error) {
      const detail = error instanceof ApiError ? error.message.replace(/^\d+:\s*/, "") : null;
      setSubmitError(detail ?? "We couldn't send your feedback. Check your connection and try again.");
    } finally {
      setSubmitting(false);
    }
  }

  if (submitted) {
    return (
      <Dialog open={open} onClose={handleClose} title="Send feedback" className="max-w-lg">
        <div role="status" className="flex flex-col items-start gap-3 rounded-md border border-success/30 bg-success-soft/40 p-5">
          <CheckCircle2 className="h-6 w-6 text-success" aria-hidden="true" />
          <div>
            <h3 className="font-display text-lg leading-tight text-fg">Feedback received</h3>
            <p className="mt-1 text-sm text-fg-muted">
              We saved your {CATEGORY_LABELS[category].toLowerCase()} in your workspace. The product team reviews every
              submission; you don&apos;t need to do anything else.
            </p>
          </div>
        </div>
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <Button variant="ghost" onClick={resetForm}>
            Send another
          </Button>
          <Button variant="primary" onClick={handleClose}>
            Done
          </Button>
        </div>
      </Dialog>
    );
  }

  return (
    <Dialog
      open={open}
      onClose={handleClose}
      title="Send feedback"
      description="Tell us what worked, what didn't, or what you'd like to see next."
      className="max-w-lg"
    >
      <form className="space-y-4" onSubmit={(event) => void handleSubmit(event)} aria-busy={submitting}>
        <div>
          <label htmlFor="feedback-category" className="text-[13px] font-medium text-fg">
            Category
          </label>
          <select
            id="feedback-category"
            className={`mt-1.5 ${CONTROL_CLASS} ${errors.category ? "border-destructive" : ""}`}
            value={category}
            onChange={(event) => setCategory(event.target.value as FeedbackCategory)}
            disabled={submitting}
            aria-invalid={Boolean(errors.category)}
            aria-describedby={errors.category ? "feedback-category-error" : undefined}
          >
            {FEEDBACK_CATEGORIES.map((value) => (
              <option key={value} value={value}>
                {CATEGORY_LABELS[value]}
              </option>
            ))}
          </select>
          <FieldError id="feedback-category-error">{errors.category}</FieldError>
        </div>

        <div>
          <Textarea
            id="feedback-message"
            name="message"
            label="Feedback message"
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            rows={6}
            maxLength={4000}
            disabled={submitting}
            aria-invalid={Boolean(errors.message)}
            aria-describedby={errors.message ? "feedback-message-error feedback-message-hint" : "feedback-message-hint"}
            className={errors.message ? "border-destructive" : ""}
          />
          <div className="mt-1 flex items-start justify-between gap-3">
            <p id="feedback-message-hint" className="text-xs text-fg-muted">
              10–4000 characters. Please don&apos;t include secrets or customer data.
            </p>
            <p className="shrink-0 text-xs tabular-nums text-fg-muted">{message.length}/4000</p>
          </div>
          <FieldError id="feedback-message-error">{errors.message}</FieldError>
        </div>

        <div>
          <Textarea
            id="feedback-context"
            name="context"
            label="What were you trying to accomplish? (optional)"
            value={context}
            onChange={(event) => setContext(event.target.value)}
            rows={2}
            maxLength={1000}
            disabled={submitting}
            aria-invalid={Boolean(errors.context)}
            aria-describedby={errors.context ? "feedback-context-error" : undefined}
            className={errors.context ? "border-destructive" : ""}
          />
          <FieldError id="feedback-context-error">{errors.context}</FieldError>
        </div>

        <div className="sm:max-w-[14rem]">
          <label htmlFor="feedback-rating" className="text-[13px] font-medium text-fg">
            Rating (optional)
          </label>
          <select
            id="feedback-rating"
            className={`mt-1.5 ${CONTROL_CLASS} ${errors.rating ? "border-destructive" : ""}`}
            value={rating ?? ""}
            onChange={(event) => setRating(event.target.value === "" ? undefined : Number(event.target.value))}
            disabled={submitting}
            aria-invalid={Boolean(errors.rating)}
            aria-describedby={errors.rating ? "feedback-rating-error" : undefined}
          >
            <option value="">No rating</option>
            {[1, 2, 3, 4, 5].map((value) => (
              <option key={value} value={value}>
                {value} {value === 1 ? "star" : "stars"}
              </option>
            ))}
          </select>
          <FieldError id="feedback-rating-error">{errors.rating}</FieldError>
        </div>

        {submitError ? (
          <div role="alert" className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive-soft/40 px-3 py-2 text-sm text-destructive">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{submitError}</span>
          </div>
        ) : null}

        <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-4">
          <Button type="button" variant="ghost" onClick={handleClose} disabled={submitting}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={submitting}>
            {submitting ? (
              <>
                <span className="h-4 w-4 animate-spin rounded-full border-2 border-on-accent/40 border-t-on-accent" aria-hidden="true" />
                Sending…
              </>
            ) : (
              <>
                <Send className="h-4 w-4" aria-hidden="true" />
                Submit feedback
              </>
            )}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
