"""Deterministic calibration of AI-proposed workflow-finding inputs.

The model proposes impact, urgency, frequency, confidence and effort. Those
proposals are preserved for audit but never set the final priority:

- impact / urgency / effort are anchored to a linked Stage 2 finding's
  structured metadata when available, otherwise to a documented category
  default;
- frequency only exceeds "low" when the cited evidence contains an actual
  number (a volume, count or duration); otherwise the model's value is capped;
- confidence is evidence-weighted and capped at 0.90;
- time to validate is a bounded plan, not a measured claim.
"""

from __future__ import annotations

from types import SimpleNamespace

from app.ai.grounding import numeric_tokens
from app.strategies.calibration import MAX_CONFIDENCE, evidence_confidence

#: Documented defaults per finding category (1-5 scale).
CATEGORY_PROFILE: dict[str, dict[str, int]] = {
    "repetitive_manual_work": {"impact": 3, "urgency": 3, "effort": 3},
    "unnecessary_approval": {"impact": 3, "urgency": 3, "effort": 2},
    "slow_handoff": {"impact": 3, "urgency": 4, "effort": 2},
    "duplicate_data_entry": {"impact": 3, "urgency": 3, "effort": 2},
    "poor_tool_integration": {"impact": 3, "urgency": 3, "effort": 3},
    "unclear_ownership": {"impact": 3, "urgency": 3, "effort": 2},
    "process_gap": {"impact": 4, "urgency": 3, "effort": 3},
    "reporting_blind_spot": {"impact": 3, "urgency": 2, "effort": 2},
    "customer_friction": {"impact": 4, "urgency": 4, "effort": 3},
    "scalability_risk": {"impact": 3, "urgency": 3, "effort": 4},
}
DEFAULT_PROFILE = {"impact": 3, "urgency": 3, "effort": 3}

METHOD = "workflow-evidence-anchored-v1"


def _bounded_int(value, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(5, number))


def _anchor(finding, key: str, fallback: int) -> tuple[int, str]:
    metadata = (getattr(finding, "metadata_json", None) or {}) if finding is not None else {}
    if isinstance(metadata, dict) and metadata.get(key) is not None:
        return _bounded_int(metadata[key], fallback), "diagnosis"
    if finding is not None and key == "impact" and getattr(finding, "severity", None):
        return _bounded_int(finding.severity, fallback), "diagnosis-severity"
    return fallback, "category-default"


def calibrate_finding_inputs(
    *,
    model_inputs: dict,
    category: str,
    diagnostic_finding,
    cited_evidence: list,
    dependencies: list[str],
    company_website: str | None,
) -> dict:
    profile = CATEGORY_PROFILE.get(category, DEFAULT_PROFILE)

    impact, impact_source = _anchor(diagnostic_finding, "impact", profile["impact"])
    urgency, urgency_source = _anchor(diagnostic_finding, "urgency", profile["urgency"])
    effort, effort_source = _anchor(diagnostic_finding, "effort", profile["effort"])
    if len(dependencies) >= 3:
        effort = min(5, effort + 1)

    # Frequency is only allowed above the low band when the evidence actually
    # contains a number that could represent volume, count or duration.
    evidenced_numbers = any(numeric_tokens(evidence.extracted_statement or "") for evidence in cited_evidence)
    model_frequency = _bounded_int(model_inputs.get("frequency_scale"), 2)
    if evidenced_numbers:
        frequency = min(model_frequency, 4)
        frequency_basis = "Evidence contains recorded numbers; model frequency bounded to 4 (never 5 without explicit volume)."
    else:
        frequency = min(model_frequency, 2)
        frequency_basis = "No evidenced volume or frequency; frequency capped at 2."

    confidence_source = diagnostic_finding
    if confidence_source is None:
        confidence_source = SimpleNamespace(category="potential_bottleneck", confidence=0.4)
    confidence, confidence_basis = evidence_confidence(confidence_source, cited_evidence, company_website)
    confidence = min(confidence, MAX_CONFIDENCE)

    time_to_validate = max(1, min(90, int(model_inputs.get("time_to_validate_days") or 14)))

    return {
        "impact": impact,
        "urgency": urgency,
        "effort": effort,
        "frequency_scale": frequency,
        "confidence": confidence,
        "time_to_validate_days": time_to_validate,
        "confidence_basis": confidence_basis,
        "calibration": {
            "method": METHOD,
            "modelInputs": {
                "impact": model_inputs.get("impact"),
                "urgency": model_inputs.get("urgency"),
                "frequencyScale": model_inputs.get("frequency_scale"),
                "confidence": model_inputs.get("confidence"),
                "effort": model_inputs.get("effort"),
                "timeToValidateDays": model_inputs.get("time_to_validate_days"),
            },
            "sources": {
                "impact": impact_source,
                "urgency": urgency_source,
                "effort": effort_source,
                "frequency": "evidence-bounded",
                "confidence": "evidence-weighted",
                "timeToValidate": "bounded-plan",
            },
            "frequencyBasis": frequency_basis,
            "confidenceBasis": confidence_basis,
            "notes": (
                "AI values are kept for comparison only. Impact/urgency/effort are anchored to Stage 2 "
                "or category defaults; frequency is evidence-bounded; confidence is evidence-weighted "
                "and capped at 0.90."
            ),
        },
    }
