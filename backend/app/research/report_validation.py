"""Deterministic claim-level validation for research reports.

A citation existing is not proof that it supports the claim. These checks are
deliberately evidence-based and explainable:

- role/entity contradictions (a CTO described as CEO, a company's title wrong),
- registered office presented as headquarters,
- "led by" investor wording with no lead in the source,
- incomplete pricing (a flat fee reported without the revenue share),
- missing funding dates that the evidence actually provides,
- generic market filler,
- low lexical support: an unsupported "fact" is downgraded to a hypothesis
  with an explicit limitation instead of being silently presented as verified.

Hard contradictions are errors (the draft is rejected and regenerated).
Weaker signals are warnings recorded in the report's evidence limitations.
"""

import re
from dataclasses import dataclass

STOPWORDS = frozenset(
    "the a an and or of to in for on with from by is are was were been being it its "
    "this that these those as at into over under about after before between during "
    "without within can could may might will would should does do did has have had "
    "not no than then so such their they them our your you we us company companies "
    "also more most other others which who whom whose what when where why how".split()
)

ROLE_WORDS = frozenset({"CEO", "CTO", "CFO", "COO", "CPO", "CMO"})

GENERIC_PHRASES = (
    "rapidly evolving",
    "rapidly emerging",
    "competitive landscape is",
    "market is expected",
    "various players",
    "dynamic market",
    "significant growth potential",
    "ever-changing",
    "in today's fast-paced",
)

MONTHS = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)

HQ_PATTERN = re.compile(
    r"\b(headquarter(?:ed|s)?|based in|hq)\b[^.;]{0,80}",
    re.I,
)
CAPITALISED_TOKEN = re.compile(r"\b([A-Z][A-Za-z0-9&.'-]{2,})\b")
WORD = re.compile(r"[A-Za-z0-9&.'-]+")
ACRONYM = re.compile(r"\b[A-Z]{2,5}\b")
COMMON_ACRONYMS = frozenset({"AI", "US", "UK", "EU", "API", "PDF", "URL", "ID", "OK", "UI", "UX", "SQL", "RSS", "MCP"})

_ORG_STOPWORDS = frozenset(
    "The A An In On At For With This That These Those Our Your Their We It Its And Or But If "
    "When Where Why How What Who New GrowthOS".split()
)


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    severity: str  # error | warning
    message: str
    finding_index: int | None = None


def _evidence_text(rows) -> str:
    return " ".join(
        filter(
            None,
            [
                " ".join(
                    [
                        row.source_title or "",
                        row.extracted_statement or "",
                        row.supporting_excerpt or "",
                    ]
                )
                for row in rows
            ],
        )
    )


def _terms(text: str) -> set[str]:
    return {term for term in re.findall(r"[a-z]{4,}", text.lower()) if term not in STOPWORDS}


def lexical_coverage(claim: str, evidence_text: str) -> tuple[float, int]:
    """Share of the claim's content terms that also occur in the evidence."""
    terms = _terms(claim)
    if not terms:
        return 1.0, 0
    matched = sum(1 for term in terms if term in evidence_text.lower())
    return matched / len(terms), len(terms)


def _normalise_role(token: str) -> str | None:
    upper = token.upper().rstrip("S")
    return upper if upper in ROLE_WORDS else None


def _role_pairs(text: str) -> dict[str, set[str]]:
    """Map capitalised entities/people to the executive roles stated nearby."""
    tokens = WORD.findall(text)
    pairs: dict[str, set[str]] = {}
    for index, token in enumerate(tokens):
        role = _normalise_role(token)
        if role is None:
            continue
        # Tight window: only a direct "Entity ROLE" pairing counts, which keeps
        # unrelated mentions elsewhere in a long sentence from causing noise.
        for candidate in tokens[max(0, index - 2) : index + 3]:
            if _normalise_role(candidate) is not None:
                continue
            if (
                candidate[:1].isupper()
                and candidate.isalpha()
                and len(candidate) >= 3
                and candidate not in _ORG_STOPWORDS
            ):
                pairs.setdefault(candidate, set()).add(role)
    return pairs


def _role_issues(claim: str, evidence_text: str, finding_index: int | None) -> list[ValidationIssue]:
    evidence_pairs = _role_pairs(evidence_text)
    issues: list[ValidationIssue] = []
    for entity, roles in _role_pairs(claim).items():
        known = evidence_pairs.get(entity)
        if not known:
            continue
        wrong = sorted(role for role in roles if role not in known)
        if wrong:
            issues.append(
                ValidationIssue(
                    "role_contradiction",
                    "error",
                    f"{entity} is described as {', '.join(wrong)} but the evidence says "
                    f"{', '.join(sorted(known))}.",
                    finding_index,
                )
            )
    return issues


def _hq_issues(claim: str, evidence_text: str, finding_index: int | None) -> list[ValidationIssue]:
    match = HQ_PATTERN.search(claim)
    if not match:
        return []
    tail = match.group(0)
    places = [token for token in CAPITALISED_TOKEN.findall(tail) if token not in _ORG_STOPWORDS]
    if not places:
        return []
    if re.search(r"headquarter", evidence_text, re.I):
        return []
    if not re.search(r"registered (office|address)", evidence_text, re.I):
        return []
    for place in places:
        if place.lower() in evidence_text.lower():
            return [
                ValidationIssue(
                    "registered_office_as_hq",
                    "error",
                    f"{place} appears only as a registered office in the evidence, not as a headquarters.",
                    finding_index,
                )
            ]
    return []


def _lead_investor_issues(claim: str, evidence_text: str, finding_index: int | None) -> list[ValidationIssue]:
    if not re.search(r"\bled by\b", claim, re.I):
        return []
    # Only the exact claim wording in the evidence establishes a lead investor;
    # an unrelated "led to" must not make "led by" pass.
    if re.search(r"\bled by\b", evidence_text, re.I):
        return []
    if re.search(r"\b(raised|round|funding|investors?|backed)\b", evidence_text, re.I):
        return [
            ValidationIssue(
                "unsupported_lead_investor",
                "error",
                "'led by' is not supported: the evidence only lists funding participants.",
                finding_index,
            )
        ]
    return []


def repair_unsupported_wording(draft, evidence_rows) -> list[str]:
    """Correct wording the evidence does not support, keeping every finding.

    Rejecting the whole draft made the model repeat the same phrase and burn
    report attempts. Corrections are deterministic and recorded as explicit
    limitations rather than silently applied:

    - unsupported "led by" -> the evidence's "from",
    - "headquartered/based in X" when X is only a registered office in the
      evidence -> "has a registered office in X".
    """
    evidence_text = _evidence_text(evidence_rows)
    evidence_has_lead = bool(re.search(r"\bled by\b", evidence_text, re.I))
    evidence_has_hq = bool(re.search(r"headquarter", evidence_text, re.I))
    registered_office = bool(re.search(r"registered (office|address)", evidence_text, re.I))

    corrections: list[str] = []

    def repair(text: str | None) -> str:
        result = text or ""
        if not evidence_has_lead and re.search(r"\bled by\b", result, re.I):
            corrections.append(
                "Reworded unsupported 'led by' to 'from' (the evidence only lists funding participants)."
            )
            result = re.sub(r"\bled by\b", "from", result, flags=re.I)
        if registered_office and not evidence_has_hq:
            place = CAPITALISED_TOKEN.search(HQ_PATTERN.search(result).group(0)) if HQ_PATTERN.search(result) else None
            if place and place.group(1).lower() in evidence_text.lower():
                corrections.append(
                    f"Reworded '{place.group(1)}' from a headquarters claim to a registered office (that is what the evidence states)."
                )
                result = re.sub(
                    r"\b(?:is\s+)?(?:headquartered|headquarters|based)\s+(?:in\s+)?",
                    "has a registered office in ",
                    result,
                    count=1,
                    flags=re.I,
                )
        return result

    draft.executive_summary = repair(draft.executive_summary)
    for name in draft.sections.model_dump():
        setattr(draft.sections, name, repair(getattr(draft.sections, name)))
    for finding in draft.findings:
        finding.description = repair(finding.description)
    return list(dict.fromkeys(corrections))


def _pricing_warnings(claim: str, evidence_text: str) -> list[str]:
    if not re.search(r"\$\s?\d", claim):
        return []
    warnings: list[str] = []
    for component, pattern in (
        ("revenue share", r"revenue share"),
        ("a percentage fee", r"\d+\s?%"),
        ("a free tier", r"\bfree\b"),
    ):
        if re.search(pattern, evidence_text, re.I) and not re.search(pattern, claim, re.I):
            warnings.append(f"Pricing may be incomplete: the evidence also mentions {component}.")
    return warnings


def _funding_date_warnings(claim: str, evidence_text: str) -> list[str]:
    amount = re.search(r"\$\s?\d+(?:\.\d+)?\s?(?:m|b|million|billion)\b", claim, re.I)
    if not amount or not re.search(r"\b(raised|funding|seed|round)\b", claim, re.I):
        return []
    if re.search(r"\b20\d\d\b", claim) or any(month in claim.lower() for month in MONTHS):
        return []
    if any(month in evidence_text.lower() for month in MONTHS):
        return ["The evidence dates the funding; state the date or say it is unknown."]
    return []


def _uncited_entity_warnings(claim: str, evidence_text: str) -> list[str]:
    """Named investors/entities in a funding claim must appear in the evidence."""
    if not re.search(r"\b(raised|funding|investor|backed|round)\b", claim, re.I):
        return []
    lowered = evidence_text.lower()
    warnings: list[str] = []
    for token in CAPITALISED_TOKEN.findall(claim):
        if token in _ORG_STOPWORDS or token.lower() in STOPWORDS or token in COMMON_ACRONYMS:
            continue
        if token.lower() not in lowered:
            warnings.append(f"Named entity {token!r} does not appear in the cited evidence.")
    return warnings


def _generic_warnings(label: str, text: str) -> list[str]:
    lowered = (text or "").lower()
    found = [phrase for phrase in GENERIC_PHRASES if phrase in lowered]
    if not found:
        return []
    return [f"{label} contains generic filler without evidence ({found[0]!r})."]


def validate_citations(draft, evidence_rows) -> list[ValidationIssue]:
    """Validate findings and sections against the supplied evidence.

    Mutates only ``draft.findings`` confidence/kind/limitation when a finding is
    weakly supported; never deletes a finding.
    """
    issues: list[ValidationIssue] = []
    by_id = {row.id: row for row in evidence_rows}
    all_text = _evidence_text(evidence_rows)

    issues.extend(_hq_issues(draft.executive_summary or "", all_text, None))
    issues.extend(_lead_investor_issues(draft.executive_summary or "", all_text, None))

    for index, finding in enumerate(draft.findings):
        cited_rows = [by_id[evidence_id] for evidence_id in finding.evidence_ids if evidence_id in by_id]
        cited_text = _evidence_text(cited_rows)
        claim = f"{finding.title}. {finding.description}"
        issues.extend(_hq_issues(claim, cited_text or all_text, index))
        issues.extend(_lead_investor_issues(claim, cited_text or all_text, index))
        issues.extend(_role_issues(claim, cited_text or all_text, index))

        for warning in _pricing_warnings(claim, cited_text):
            issues.append(ValidationIssue("pricing_component", "warning", warning, index))
        for warning in _funding_date_warnings(claim, cited_text):
            issues.append(ValidationIssue("funding_date", "warning", warning, index))
        for warning in _uncited_entity_warnings(claim, cited_text):
            issues.append(ValidationIssue("uncited_entity", "warning", warning, index))

        coverage, term_count = lexical_coverage(claim, cited_text)
        if term_count >= 6 and coverage < 0.3:
            note = (
                f"Only {coverage:.0%} of this claim's terms appear in its cited evidence; "
                "it is not presented as a verified fact."
            )
            if finding.kind == "fact":
                finding.kind = "hypothesis"
            finding.limitation = f"{finding.limitation} {note}".strip()
            issues.append(ValidationIssue("low_lexical_support", "warning", f"{finding.title!r}: {note}", index))

        for acronym in sorted(set(ACRONYM.findall(claim)) - COMMON_ACRONYMS):
            if acronym.lower() not in cited_text.lower():
                issues.append(
                    ValidationIssue(
                        "uncited_acronym",
                        "warning",
                        f"{finding.title!r} mentions {acronym} but its cited evidence does not.",
                        index,
                    )
                )

    for name, text in draft.sections.model_dump().items():
        for message in _generic_warnings(f"section {name}", text):
            issues.append(ValidationIssue("generic_filler", "warning", message))
        issues.extend(_hq_issues(text, all_text, None))
        issues.extend(_lead_investor_issues(text, all_text, None))
        issues.extend(_role_issues(text, all_text, None))
    for message in _generic_warnings("executive summary", draft.executive_summary or ""):
        issues.append(ValidationIssue("generic_filler", "warning", message))
    return issues
