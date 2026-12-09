"""Deterministic, explainable prioritisation for workflow findings.

The AI proposes the qualitative inputs; this module owns the arithmetic. Every
factor is normalised to 0-1 and multiplied by a documented weight:

```
score = impact*30 + confidence*20 + urgency*15 + frequency*15
        + effort*10 + timeToValidate*5 + lowDependencies*5
```

Effort, time to validate and dependencies are inverted (lower is better).
Nothing is sampled or benchmarked from an invented figure.
"""

from __future__ import annotations

WEIGHTS: dict[str, int] = {
    "impact": 30,
    "confidence": 20,
    "urgency": 15,
    "frequency": 15,
    "effort": 10,
    "timeToValidate": 5,
    "dependencies": 5,
}

#: Days after which validation speed no longer earns points.
TIME_HORIZON_DAYS = 90
#: Dependencies beyond this count stop reducing the score further.
MAX_DEPENDENCIES = 5


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _scale_1_5(value: int | float | None, default: int = 3) -> float:
    number = value if isinstance(value, (int, float)) else default
    return _clamp((float(number) - 1) / 4)


def _inverse_1_5(value: int | float | None, default: int = 3) -> float:
    return 1 - _scale_1_5(value, default)


def _time_factor(days: int | None) -> float:
    bounded = max(0, min(int(days or 14), TIME_HORIZON_DAYS))
    return 1 - bounded / TIME_HORIZON_DAYS


def _dependency_factor(count: int) -> float:
    return 1 - min(max(count, 0), MAX_DEPENDENCIES) / MAX_DEPENDENCIES


def explain_finding(
    *,
    impact: int,
    confidence: float,
    urgency: int,
    frequency_scale: int,
    effort: int,
    time_to_validate_days: int,
    dependency_count: int,
) -> dict:
    """Full factor breakdown, persisted with every finding."""
    confidence = _clamp(float(confidence or 0))
    factors = [
        ("Impact", f"{impact}/5", _scale_1_5(impact), WEIGHTS["impact"]),
        ("Confidence", f"{round(confidence * 100)}%", confidence, WEIGHTS["confidence"]),
        ("Urgency", f"{urgency}/5", _scale_1_5(urgency), WEIGHTS["urgency"]),
        ("Frequency / scale", f"{frequency_scale}/5", _scale_1_5(frequency_scale), WEIGHTS["frequency"]),
        ("Effort (inverted)", f"{effort}/5", _inverse_1_5(effort), WEIGHTS["effort"]),
        (
            "Time to validate (inverted)",
            f"{time_to_validate_days} days",
            _time_factor(time_to_validate_days),
            WEIGHTS["timeToValidate"],
        ),
        ("Low dependencies", f"{dependency_count} declared", _dependency_factor(dependency_count), WEIGHTS["dependencies"]),
    ]
    explained = [
        {
            "label": label,
            "raw": raw,
            "normalised": round(normalised, 3),
            "weight": weight,
            "points": round(normalised * weight, 2),
        }
        for label, raw, normalised, weight in factors
    ]
    score = max(0, min(100, round(sum(item["points"] for item in explained))))
    return {
        "score": score,
        "factors": explained,
        "formula": (
            "impact*30 + confidence*20 + urgency*15 + frequency*15 + effort*10 "
            "+ timeToValidate*5 + lowDependencies*5"
        ),
        "notes": "Deterministic from recorded fields; lower effort, validation time and dependencies score higher.",
    }


def score_finding(**kwargs) -> int:
    return explain_finding(**kwargs)["score"]
