"""Deterministic calibration of AI-proposed strategy inputs.

The model proposes qualitative inputs, but it tends to rate everything at the
maximum (5/5 effort, 100% confidence). Those numbers are not evidence. This
module anchors each input in records that already exist:

- impact / urgency / effort: the Stage 2 diagnostic finding's structured
  metadata when present, otherwise a documented category default;
- cost: derived from execution effort plus the number of declared
  dependencies (a relative level, never a currency amount);
- confidence: the diagnosis confidence, adjusted by cited-evidence
  corroboration, capped at 0.90 because no strategy is a certainty.

The model's own values are preserved in the breakdown for comparison but never
override the evidence anchor. No calibration figure is sampled or invented.
"""

from __future__ import annotations

from math import ceil

from app.research import evidence_quality

#: Documented fallbacks when an older diagnosis predates structured metadata.
CATEGORY_PROFILE: dict[str, dict[str, int]] = {
    "confirmed_issue": {"impact": 4, "urgency": 4, "effort": 3},
    "potential_bottleneck": {"impact": 3, "urgency": 3, "effort": 3},
    "recommendation": {"impact": 3, "urgency": 2, "effort": 2},
    "unknown_area": {"impact": 2, "urgency": 2, "effort": 2},
}
DEFAULT_PROFILE = {"impact": 3, "urgency": 3, "effort": 3}
CATEGORY_CONFIDENCE = {
    "confirmed_issue": 0.6,
    "potential_bottleneck": 0.5,
    "recommendation": 0.5,
    "unknown_area": 0.3,
}
MAX_CONFIDENCE = 0.90
MIN_CONFIDENCE = 0.05
MAX_CORROBORATION_BONUS = 0.15

METHOD = "diagnosis-anchored-v1"


def _bounded_int(value, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(5, number))


def _profile(finding) -> dict[str, int]:
    category = (getattr(finding, "category", "") or "").lower()
    return CATEGORY_PROFILE.get(category, DEFAULT_PROFILE)


def _metadata(finding) -> dict:
    metadata = getattr(finding, "metadata_json", None) or {}
    return metadata if isinstance(metadata, dict) else {}


def derive_cost(effort: int, dependencies: list[str]) -> int:
    """Relative cost level from effort and dependency count (never money).

    More effort and more external dependencies mean a more expensive test to
    run. The result is a 1-5 ordinal for prioritisation, not a currency value.
    """
    return max(1, min(5, ceil((effort + min(len(dependencies), 4)) / 2)))


def evidence_confidence(
    finding,
    cited_evidence: list,
    company_website: str | None,
) -> tuple[float, str]:
    """Evidence-weighted confidence with an explicit, readable basis."""
    category = (getattr(finding, "category", "") or "").lower()
    base = getattr(finding, "confidence", None)
    if base is None:
        base = CATEGORY_CONFIDENCE.get(category, 0.4)
    base = max(0.0, min(1.0, float(base)))

    domains = {
        evidence_quality.source_domain(evidence.source_url or "") for evidence in cited_evidence
    }
    domains.discard("")
    independent = sorted(
        domain for domain in domains if not evidence_quality.is_company_domain(domain, company_website)
    )
    bonus = min(len(independent), 3) * 0.05
    reasons = [f"Diagnosis confidence {round(base, 2)}"]
    if independent:
        reasons.append(f"{len(independent)} independent domain(s)")
    if len(cited_evidence) >= 2:
        bonus += 0.05
        reasons.append(f"{len(cited_evidence)} cited evidence records")
    if not cited_evidence:
        bonus -= 0.10
        reasons.append("no cited evidence")
    elif not independent:
        reasons.append("company-published evidence only")
    if category == "confirmed_issue":
        bonus += 0.05
        reasons.append("confirmed issue")
    confidence = round(max(MIN_CONFIDENCE, min(MAX_CONFIDENCE, base + bonus)), 2)
    if base + bonus > MAX_CONFIDENCE:
        reasons.append(f"capped at {MAX_CONFIDENCE}")
    return confidence, "; ".join(reasons)


def calibrate_strategy_inputs(
    *,
    model_inputs: dict,
    finding,
    cited_evidence: list,
    dependencies: list[str],
    company_website: str | None,
) -> dict:
    """Return evidence-anchored inputs plus a persisted explanation.

    ``model_inputs`` is the AI's proposal. It is never discarded silently: it is
    recorded under ``calibration.modelInputs`` so a founder can see where the
    model disagreed with the evidence.
    """
    metadata = _metadata(finding)
    profile = _profile(finding)

    impact = _bounded_int(metadata.get("impact"), profile["impact"])
    urgency = _bounded_int(metadata.get("urgency"), profile["urgency"])
    effort = _bounded_int(metadata.get("effort"), profile["effort"])
    cost = derive_cost(effort, dependencies)
    confidence, confidence_basis = evidence_confidence(finding, cited_evidence, company_website)

    return {
        "impact": impact,
        "urgency": urgency,
        "effort": effort,
        "cost": cost,
        "confidence": confidence,
        "confidence_basis": confidence_basis,
        "calibration": {
            "method": METHOD,
            "modelInputs": {
                "impact": model_inputs.get("impact"),
                "urgency": model_inputs.get("urgency"),
                "effort": model_inputs.get("effort"),
                "cost": model_inputs.get("cost"),
                "confidence": model_inputs.get("confidence"),
            },
            "sources": {
                "impact": "diagnosis" if metadata.get("impact") else "category-default",
                "urgency": "diagnosis" if metadata.get("urgency") else "category-default",
                "effort": "diagnosis" if metadata.get("effort") else "category-default",
                "cost": "derived-effort-dependencies",
                "confidence": "evidence-weighted",
            },
            "confidenceBasis": confidence_basis,
            "citedEvidence": len(cited_evidence),
            "notes": (
                "AI values are kept for comparison only. Impact/urgency/effort come from the Stage 2 "
                "finding or a documented category default; cost is an ordinal derived from effort and "
                "dependencies; confidence is evidence-weighted and capped at 0.90."
            ),
        },
    }
