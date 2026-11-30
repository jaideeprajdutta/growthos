"use client";

import { getToken } from "@/lib/auth-token";
import { growthosApi } from "@/lib/api";
import type { ProductEventMetadata, ProductEventType } from "@/types";

const SESSION_KEY_PREFIX = "growthos:analytics:";

function makeEventId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

/**
 * Fire-and-forget first-party product analytics.
 *
 * Events contain only allowlisted metadata; network failures are intentionally
 * silent so analytics can never slow down or break a product workflow. The
 * backend deduplicates the same event id, and `oncePerSession` avoids repeated
 * browser-side emissions during a single tab session.
 */
export function trackProductEvent(
  eventType: ProductEventType,
  metadata: ProductEventMetadata = {},
  options: { eventId?: string; oncePerSession?: boolean } = {}
): void {
  if (typeof window === "undefined" || !getToken()) return;

  const eventId = options.eventId ?? makeEventId();
  if (options.oncePerSession) {
    const key = `${SESSION_KEY_PREFIX}${eventType}:${options.eventId ?? "auto"}`;
    if (window.sessionStorage.getItem(key) === "1") return;
    window.sessionStorage.setItem(key, "1");
  }

  void growthosApi.recordProductEvent(eventType, eventId, metadata).catch(() => undefined);
}
