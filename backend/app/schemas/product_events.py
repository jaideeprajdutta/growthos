"""Schemas for privacy-conscious first-party product events."""

import math
import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

EVENT_TYPES = frozenset(
    {
        "user_registered",
        "user_logged_in",
        "user_returned",
        "company_created",
        "onboarding_completed",
        "research_started",
        "research_completed",
        "evidence_viewed",
        "diagnosis_started",
        "diagnosis_completed",
        "opportunity_created",
        "opportunity_selected",
        "experiment_created",
        "task_completed",
        "measurement_recorded",
        "outcome_reviewed",
    }
)

# Narrow allowlist: IDs and workflow states only. Free-form content, emails,
# URLs, names and credentials can never enter the analytics table.
ALLOWED_METADATA_KEYS = frozenset(
    {
        "companyId",
        "researchRunId",
        "diagnosticRunId",
        "opportunityId",
        "strategyId",
        "experimentId",
        "taskId",
        "resultId",
        "status",
        "source",
        "count",
        "step",
    }
)

_EVENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,80}$")
MAX_METADATA_ITEMS = 12
MAX_METADATA_VALUE_LENGTH = 120


def normalize_metadata(value: dict[str, object]) -> dict[str, str | int | float | bool]:
    """Return only allowlisted scalar metadata, or raise a clear validation error."""
    if not isinstance(value, dict):
        raise ValueError("Event metadata must be an object.")
    if len(value) > MAX_METADATA_ITEMS:
        raise ValueError("Event metadata has too many properties.")

    cleaned: dict[str, str | int | float | bool] = {}
    for key, item in value.items():
        if key not in ALLOWED_METADATA_KEYS:
            raise ValueError(f"Unsupported analytics property: {key}")
        if isinstance(item, bool):
            cleaned[key] = item
        elif isinstance(item, int):
            if not -(10**12) <= item <= 10**12:
                raise ValueError(f"Analytics property {key} is out of range.")
            cleaned[key] = item
        elif isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError(f"Analytics property {key} must be finite.")
            cleaned[key] = item
        elif isinstance(item, str):
            if len(item) > MAX_METADATA_VALUE_LENGTH:
                raise ValueError(f"Analytics property {key} is too long.")
            text = " ".join(item.split())
            if text:
                cleaned[key] = text
        elif item is None:
            continue
        else:
            raise ValueError(f"Analytics property {key} must be a scalar value.")
    return cleaned


class ProductEventCreate(BaseModel):
    eventType: str = Field(min_length=3, max_length=80)
    eventId: str = Field(min_length=8, max_length=80)
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)

    @field_validator("eventType")
    @classmethod
    def known_event_type(cls, value: str) -> str:
        if value not in EVENT_TYPES:
            raise ValueError("Unsupported product event type.")
        return value

    @field_validator("eventId")
    @classmethod
    def safe_event_id(cls, value: str) -> str:
        if not _EVENT_ID_PATTERN.fullmatch(value):
            raise ValueError("Event id must be 8-80 URL-safe characters.")
        return value

    @field_validator("metadata")
    @classmethod
    def safe_metadata(cls, value: dict[str, object]) -> dict[str, str | int | float | bool]:
        return normalize_metadata(value)


class ProductEventAck(BaseModel):
    eventId: str
    status: Literal["recorded", "duplicate"]
