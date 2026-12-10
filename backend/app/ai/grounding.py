"""Deterministic evidence-grounding validation for AI-generated content.

AI providers can emit absolute or unsupported numeric claims (funding amounts,
percentages, pricing, performance figures) that are not traceable to the
supporting evidence statements. Prompts alone are not sufficient enforcement, so
this module adds deterministic checks:

- Every numeric token in an AI claim must also appear in a supporting evidence
  statement (same numeric value + unit), otherwise the claim is unsupported.
- Absolute / superlative / negative claims ("the first …", "no … exists") are
  unsupported unless explicitly qualified (reported, estimated, hypothesised, ...).

Generation flows raise ``AIError`` when unsupported claims are detected so bad
output is never silently persisted as a successful generation.
"""

import logging
import math
import re
from typing import Sequence

logger = logging.getLogger("growthos.ai.grounding")

# Evidence references are appended to AI finding text as ``[uuid]`` markers.
# They are identifiers, not numeric claims, and must not be tokenised as numbers.
_EVIDENCE_REF_RE = re.compile(r"\[[^\]]*\]")
_EVIDENCE_ID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)


def _clean(text: str) -> str:
    cleaned = text or ""
    cleaned = _EVIDENCE_REF_RE.sub(" ", cleaned)
    cleaned = _EVIDENCE_ID_RE.sub(" ", cleaned)
    return cleaned


_UNCERTAINTY_MARKERS: tuple[str, ...] = (
    "reported",
    "according",
    "per source",
    "based on",
    "cited",
    "hypothes",
    "assumption",
    "assumptions",
    "would",
    "could",
    "might",
    "may",
    "estimated",
    "approximately",
    "roughly",
    "about",
    "around",
    "projected",
    "expected",
    "predicted",
    "forecast",
    "potential",
    "possibly",
    "suggest",
    "suggested",
    "should",
    "likely",
    "claimed",
    "alleged",
    "unverified",
    "unknown",
    "cannot",
    "plan",
    "plans",
    "planned",
    "claims",
)

_ABSOLUTE_RE = re.compile(r"\bthe\s+(first|only|sole|largest|biggest|best|cheapest|fastest|most[a-z]*)\b", re.IGNORECASE)

# "The first session/dashboard/30 days" is an ordinal in a sequence, not a
# market-uniqueness claim. "The only evidence supplied is..." is a statement
# about the evidence corpus, not a claim about the company. "The first native
# billing integration" and "the only billing integration" stay absolute.
_TEMPORAL_FIRST_FOLLOWERS = frozenset(
    {
        "time",
        "session",
        "week",
        "month",
        "day",
        "year",
        "quarter",
        "hour",
        "minute",
        "visit",
        "interaction",
        "login",
        "purchase",
        "dashboard",
        "cohort",
        "iteration",
        "touchpoint",
        "call",
        "email",
        "step",
        "run",
        "test",
        "experiment",
        "version",
    }
)
_EVIDENCE_NOUNS = frozenset({"evidence"})
#: "The only evidence supplied/available/cited…" is a meta statement. The noun
#: alone is not enough: "the only evidence of revenue" remains a company claim.
_EVIDENCE_META_CONTEXT = frozenset(
    {
        "supplied",
        "provided",
        "available",
        "cited",
        "recorded",
        "collected",
        "gathered",
        "reviewed",
        "listed",
        "shown",
        "submitted",
        "present",
    }
)
#: A source-meta statement must name an actual corpus object (a domain or the
#: company website) and stop there. "The only source available is subscriptions
#: for revenue" and "example.com for revenue" do not qualify.
_SOURCE_META_RE = re.compile(
    r"the only sources?\s+"
    r"(?:supplied|provided|available|cited|recorded|collected|gathered|reviewed|listed|shown|submitted|present)\b"
    r"[^.;]{0,60}?\b(?:is|are)\s+"
    r"(?:[a-z0-9][a-z0-9.-]*\.(?:com|org|net|io|ai|co|dev|app|test|example)|the company website)\b"
    r"(?=\s*(?:[,.;]|$|\bwhich\b|\bthat\b))",
    re.IGNORECASE,
)
#: Units that cannot by themselves turn a number into an identifier. Tokens
#: without one of these are omitted from fingerprints entirely.
_SAFE_NUMERIC_UNITS = frozenset({"pct", "mo", "yr", "wk", "day", "hr", "m", "b", "k", "qtr"})


def _next_token(text: str) -> str:
    match = re.match(r"[^A-Za-z0-9]*([A-Za-z0-9]+)", text or "")
    return (match.group(1) if match else "").lower()


def _next_tokens(text: str, count: int) -> list[str]:
    return [token.lower() for token in re.findall(r"[A-Za-z0-9]+", text or "")[:count]]


def _has_absolute_claim(sentence: str) -> bool:
    """True when the sentence asserts an absolute, ignoring meta exemptions."""
    for match in _ABSOLUTE_RE.finditer(sentence):
        keyword = match.group(1).lower()
        following = sentence[match.end() :]
        follower = _next_token(following)
        if keyword == "first" and (follower.isdigit() or follower in _TEMPORAL_FIRST_FOLLOWERS):
            continue
        if keyword in ("only", "sole"):
            tokens = _next_tokens(following, 2)
            if (
                tokens
                and tokens[0] in _EVIDENCE_NOUNS
                and len(tokens) > 1
                and tokens[1] in _EVIDENCE_META_CONTEXT
            ):
                continue
            if _SOURCE_META_RE.match(sentence, match.start()):
                continue
        return True
    return False

_NEGATED_EXISTENCE_RE = re.compile(
    r"\bno\b[^.;]{0,90}\b(exists|programme|program|feature|integration|option|tool|alternative|support|capability|product|service|market)\b",
    re.IGNORECASE,
)
#: Absolute claims with a company subject. Deliberately syntactic and narrow:
#: it does not fire on evidence-corpus limitations (those are skipped earlier)
#: and qualified statements ("reportedly", "according to the evidence") pass.
_COMPANY_ABSOLUTE_RE = re.compile(
    # The company has no/never/not <claim noun>
    r"\b(?:the company|the business|the firm|we|our company)\b[^.;]{0,60}?"
    r"\b(?:has|have|had)\b[^.;]{0,25}?\b(?:no|never|not|zero)\b[^.;]{0,30}?"
    r"\b(?:funding|competitors?|customers?|revenue|product updates?|announced|launched)\b"
    r"(?!\s+(?:information|data|records?)\b)"
    # The company does not have any <claim noun>
    r"|\b(?:the company|the business|the firm|we|our company)\b[^.;]{0,60}?"
    r"\b(?:does not have|did not have|doesn't have|didn't have)\b[^.;]{0,25}?\bany\b[^.;]{0,30}?"
    r"\b(?:funding|competitors?|customers?|revenue|product updates?)\b"
    r"(?!\s+(?:information|data|records?)\b)"
    r"|\b(?:the company|the business|the firm|we|our company)\b[^.;]{0,40}?"
    r"\b(?:lacks?|(?:is|are) without|possesses?)\b[^.;]{0,20}?\b(?:no\s+)?"
    r"\b(?:funding|competitors?|customers?|revenue)\b"
    r"(?!\s+(?:information|data|records?)\b)"
    # The company has yet to announce/launch
    r"|\b(?:the company|the business|the firm|we|our company)\b[^.;]{0,40}?"
    r"\b(?:has|have|had)\s+yet\s+to\b[^.;]{0,20}?\b(?:announce|launch)\b"
    # There are no competitors/alternatives
    r"|\bthere\s+(?:are|is|were|was)\s+(?:currently\s+|presently\s+)?no\b[^.;]{0,30}?"
    r"\b(?:competitors?|alternatives?)\b"
    # We operate/serve/sell exclusively|solely|only
    r"|\b(?:the company|the business|our company|we)\b[^.;]{0,60}?"
    r"\b(?:operates?|serves?|sells?|does business)\b[^.;]{0,30}?"
    r"\b(?:exclusively|solely|only)\b"
    # We exclusively|solely|only operate/serve/sell
    r"|\b(?:the company|the business|our company|we)\b[^.;]{0,60}?"
    r"\b(?:exclusively|solely|only)\b[^.;]{0,30}?"
    r"\b(?:operates?|serves?|sells?)\b",
    re.IGNORECASE,
)
# "The evidence contains no market share data" is a limitation statement, not
# a negative claim about the company. Genuine "no X exists" claims do not
# mention evidence/data and are still flagged.
_EVIDENCE_LIMITATION_RE = re.compile(
    r"\b(no|not|none|absent|unavailable|insufficient|lacks?|missing)\b[^.]{0,120}"
    r"\b(evidence|data|metrics?|information|disclosure|sources?|reports?)\b"
    r"|\b(evidence|data|information|sources?)\b[^.]{0,120}"
    r"\b(no|not|none|absent|unavailable|insufficient|lacks?|missing)\b",
    re.IGNORECASE,
)

_NUMBER_RE = re.compile(r"(?<![A-Za-z])\d+(?:[.,]\d+)*")
_DATE_PATTERN = (
    r"(?:\d{4}-\d{2}-\d{2}"
    r"|(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{1,2},?\s+\d{4}"
    r"|\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{4})"
)
#: A date attached to an evidence/research corpus observation. Only the date is
#: removed before numeric validation; any other figure in the sentence is kept.
_CORPUS_DATE_RE = re.compile(
    r"\b(?:evidence|research|sources?|data|pages?|coverage|observations?)\b"
    r"[^.;]{0,40}?"
    r"\b(?:observed|collected|gathered|reviewed|recorded|dated|available|supplied|provided|as of)\b"
    r"[^.;]{0,15}?"
    r"(?:on\s+)?"
    r"(?P<date>" + _DATE_PATTERN + r")",
    re.IGNORECASE,
)
# Longest/most specific forms first. Aliases on both sides map to one code so
# "per year" and "yearly" agree, while a different value or unit still fails.
_UNIT_WORDS: tuple[tuple[str, str], ...] = (
    ("million", "m"),
    ("billions", "b"),
    ("billion", "b"),
    ("mn", "m"),
    ("bn", "b"),
    ("mil", "m"),
    ("mm", "m"),
    ("thousand", "k"),
    ("per annum", "yr"),
    ("annually", "yr"),
    ("annual", "yr"),
    ("yearly", "yr"),
    ("years", "yr"),
    ("year", "yr"),
    ("quarterly", "qtr"),
    ("quarters", "qtr"),
    ("quarter", "qtr"),
    ("months", "mo"),
    ("monthly", "mo"),
    ("month", "mo"),
    ("weekly", "wk"),
    ("weeks", "wk"),
    ("week", "wk"),
    ("daily", "day"),
    ("days", "day"),
    ("day", "day"),
    ("hourly", "hr"),
    ("hours", "hr"),
    ("hour", "hr"),
    ("m", "m"),
    ("b", "b"),
)

# Structured annotations are metadata, not factual claims:
#   Confidence: 0.40 · Severity: high · Confidence score = 0.8
# A separator is required so ordinary prose ("customer confidence rose 92%")
# is still validated.
_METADATA_ANNOTATION_RE = re.compile(
    r"\b(?:confidence|severity)(?:\s+(?:score|level|rating))?\s*[:=]\s*"
    r"(?:\d+(?:\.\d+)?\s*%?|high|medium|low|critical|info|warning|error)\b",
    re.IGNORECASE,
)


def strip_metadata_annotations(text: str) -> str:
    """Remove confidence/severity labels while keeping the surrounding claim."""
    return _METADATA_ANNOTATION_RE.sub(" ", text or "")


def numeric_tokens(text: str) -> set[str]:
    """Return canonical ``value|unit`` tokens for every number in ``text``.

    Units are normalised (percent, million/billion, month/year, ...) so that a
    claim like ``$5,000/month`` and an evidence statement like ``$5,000 a month``
    resolve to the same token. Bracketed evidence references (``[...]``) and
    UUID-shaped identifiers are stripped first so identifiers are never read as
    numeric claims.
    """
    raw = _clean(text)
    tokens: set[str] = set()
    for match in _NUMBER_RE.finditer(raw):
        value_str = match.group(0).replace(",", "")
        try:
            value = float(value_str)
        except ValueError:
            continue
        unit = ""
        window = raw[match.end() : match.end() + 32]
        if "%" in window[:4]:
            unit = "pct"
        else:
            lowered = window.lower()
            for word, code in _UNIT_WORDS:
                if re.search(rf"\b{re.escape(word)}\b", lowered):
                    unit = code
                    break
        tokens.add(f"{value:g}|{unit}")
    return tokens


def supporting_tokens(statements: Sequence[str]) -> set[str]:
    """Union of numeric tokens across the supporting evidence statements."""
    tokens: set[str] = set()
    for statement in statements or []:
        tokens |= numeric_tokens(statement)
    return tokens


def _sentences(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text or "")
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    return [part.strip() for part in parts if len(part.strip()) > 0]


def _claim_sentences(text: str) -> list[str]:
    """Sentences with metadata annotations removed, ready for claim checks."""
    sentences = []
    for sentence in _sentences(_clean(text)):
        stripped = strip_metadata_annotations(sentence).strip()
        if stripped:
            sentences.append(stripped)
    return sentences


def _without_corpus_dates(text: str) -> str:
    """Remove dates that describe when the evidence corpus was observed.

    Business dates (founding, funding, launches) are left in place and remain
    subject to numeric validation.
    """

    def strip(match: re.Match) -> str:
        whole = match.group(0)
        start = match.start("date") - match.start(0)
        end = match.end("date") - match.start(0)
        return whole[:start] + " " + whole[end:]

    return _CORPUS_DATE_RE.sub(strip, text or "")


def _is_qualified(sentence: str) -> bool:
    lowered = sentence.lower()
    return any(marker in lowered for marker in _UNCERTAINTY_MARKERS)


def _company_claim_qualified(sentence: str) -> bool:
    """Attribution is a qualifier only when it names the evidence corpus.

    "According to available sources" is a vague attribution and must not by
    itself excuse an absolute company claim; "according to the evidence" is an
    explicit evidence attribution. Other hedges ("reportedly", "suggest") keep
    working.
    """
    lowered = sentence.lower()
    if "according" in lowered and "evidence" not in lowered:
        return any(marker in lowered for marker in _UNCERTAINTY_MARKERS if marker != "according")
    return _is_qualified(lowered)


def _company_absolute_claim(sentence: str) -> bool:
    """True for an unqualified absolute claim asserted with a company subject."""
    lowered = sentence.lower()
    match = _COMPANY_ABSOLUTE_RE.search(lowered)
    if match is None or _company_claim_qualified(lowered):
        return False
    # A claim embedded after "that ..." is attributed to the outer statement
    # (often an evidence limitation), not asserted directly.
    prefix = lowered[max(0, match.start() - 5) : match.start()]
    return not prefix.endswith("that ")


def find_unsupported_claims(text: str, supporting_statements: Sequence[str]) -> list[str]:
    """Return sentences containing unsupported numeric or absolute claims.

    A claim is unsupported when its numeric tokens are absent from the
    supporting evidence, or when it asserts an absolute/superlative/negated
    existence without an uncertainty qualifier.
    """
    unsupported: list[str] = []
    seen: set[str] = set()

    def _flag(sentence: str) -> None:
        cleaned = sentence.strip()
        if not cleaned or cleaned in seen:
            return
        seen.add(cleaned)
        unsupported.append(cleaned)

    supported = supporting_tokens(supporting_statements)
    for sentence in _claim_sentences(text):
        if numeric_tokens(_without_corpus_dates(sentence)) - supported:
            _flag(sentence)

    for sentence in _claim_sentences(text):
        if _EVIDENCE_LIMITATION_RE.search(sentence) and not _COMPANY_ABSOLUTE_RE.search(sentence):
            # Honest statement about what the evidence lacks; numeric claims
            # were already checked in the loop above.
            continue
        lowered = sentence.lower()
        if _has_absolute_claim(lowered) and not _is_qualified(lowered):
            _flag(sentence)
        if _NEGATED_EXISTENCE_RE.search(lowered) and not _is_qualified(lowered):
            _flag(sentence)
        company_match = _COMPANY_ABSOLUTE_RE.search(lowered)
        if _company_absolute_claim(sentence):
            _flag(sentence)

    return unsupported


def validate_claims_grounded(text: str, supporting_statements: Sequence[str]) -> list[str]:
    """Public wrapper: return unsupported claims for ``text`` (empty when grounded)."""
    return find_unsupported_claims(text, supporting_statements)


def sanitize_numeric_tokens(tokens: Sequence[str]) -> list[str]:
    """Return bounded, non-identifying representations of unsupported numbers.

    Only tokens with a recognised business unit survive, reduced to one
    significant digit (``999|mo`` -> ``1e+03|mo``). Unit-less fragments - the
    shape phone, card and account numbers take - are omitted entirely.
    """
    safe: set[str] = set()
    for token in tokens:
        value_part, _separator, unit = str(token).partition("|")
        if unit not in _SAFE_NUMERIC_UNITS:
            continue
        try:
            value = float(value_part)
        except ValueError:
            continue
        if not math.isfinite(value):
            continue
        safe.add(f"{value:.0e}|{unit}")
    return sorted(safe)


def classify_unsupported_claim(text: str, supporting_statements: Sequence[str]) -> dict:
    """Sanitized fingerprint for one rejected claim.

    Returns only a claim class and bucketed numeric tokens - never the claim
    text itself - so the audit can be persisted without storing AI free text or
    identifier fragments.
    """
    supported = supporting_tokens(supporting_statements)
    numeric = sorted(numeric_tokens(_without_corpus_dates(text)) - supported)
    absolute = False
    for sentence in _claim_sentences(text):
        lowered = sentence.lower()
        if (
            (
                _ABSOLUTE_RE.search(lowered) or _NEGATED_EXISTENCE_RE.search(lowered)
            )
            and not _is_qualified(lowered)
        ) or _company_absolute_claim(sentence):
            absolute = True
            break
    if numeric and absolute:
        claim_class = "numeric+absolute"
    elif numeric:
        claim_class = "numeric"
    elif absolute:
        claim_class = "absolute"
    else:
        claim_class = "other"
    return {
        "claimClass": claim_class,
        "numericTokens": sanitize_numeric_tokens(numeric),
        "absolute": absolute,
    }
