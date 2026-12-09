"""Transparent, deterministic prioritisation for strategies and experiments.

The AI proposes the qualitative inputs (impact, urgency, effort, cost, time to
learn, dependencies, confidence); this module owns the arithmetic. Nothing is
sampled, guessed or scaled from an invented benchmark - every point in the
score is traceable to a recorded field.

```
score = impact*30 + confidence*20 + urgency*20 + effort*15 + time*10 + cost*5
        - dependency_penalty
```

Each factor is normalised to 0-1 first (effort, cost, time and dependencies are
inverted: lower is better), then clamped to 0-100.
"""

from __future__ import annotations

from dataclasses import dataclass

WEIGHTS: dict[str, int] = {
    "impact": 30,
    "confidence": 20,
    "urgency": 20,
    "effort": 15,
    "timeToLearn": 10,
    "cost": 5,
}

#: Days after which learning speed no longer earns points.
TIME_HORIZON_DAYS = 90
#: Each declared dependency costs one point, capped so it cannot dominate.
MAX_DEPENDENCY_PENALTY = 5


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _scale_1_5(value: int | float | None, default: int = 3) -> float:
    number = value if isinstance(value, (int, float)) else default
    return _clamp((float(number) - 1) / 4)


def _inverse_1_5(value: int | float | None, default: int = 3) -> float:
    return 1 - _scale_1_5(value, default)


def _time_factor(days: int | None) -> float:
    bounded = max(0, min(int(days or 30), TIME_HORIZON_DAYS))
    return 1 - bounded / TIME_HORIZON_DAYS


@dataclass(frozen=True)
class Factor:
    label: str
    raw: str
    normalised: float
    weight: int
    points: float

    def as_dict(self) -> dict:
        return {
            "label": self.label,
            "raw": self.raw,
            "normalised": round(self.normalised, 3),
            "weight": self.weight,
            "points": round(self.points, 2),
        }


def explain_strategy(strategy) -> dict:
    """Return the full, human-readable score breakdown for a strategy."""
    dependencies = list(getattr(strategy, "dependencies", None) or [])
    confidence = _clamp(float(getattr(strategy, "confidence", 0.5) or 0.5))
    factors = [
        Factor("Impact", f"{getattr(strategy, 'impact', 3)}/5", _scale_1_5(getattr(strategy, "impact", 3)), WEIGHTS["impact"], 0),
        Factor("Confidence", f"{round(confidence * 100)}%", confidence, WEIGHTS["confidence"], 0),
        Factor("Urgency", f"{getattr(strategy, 'urgency', 3)}/5", _scale_1_5(getattr(strategy, "urgency", 3)), WEIGHTS["urgency"], 0),
        Factor("Effort (inverted)", f"{getattr(strategy, 'effort', 3)}/5", _inverse_1_5(getattr(strategy, "effort", 3)), WEIGHTS["effort"], 0),
        Factor(
            "Time to learn (inverted)",
            f"{getattr(strategy, 'time_to_learn_days', 30)} days",
            _time_factor(getattr(strategy, "time_to_learn_days", 30)),
            WEIGHTS["timeToLearn"],
            0,
        ),
        Factor("Cost (inverted)", f"{getattr(strategy, 'cost', 3)}/5", _inverse_1_5(getattr(strategy, "cost", 3)), WEIGHTS["cost"], 0),
    ]
    explained = [
        Factor(factor.label, factor.raw, factor.normalised, factor.weight, factor.normalised * factor.weight)
        for factor in factors
    ]
    subtotal = sum(factor.points for factor in explained)
    dependency_penalty = min(len(dependencies), MAX_DEPENDENCY_PENALTY)
    total = max(0, min(100, round(subtotal - dependency_penalty)))
    return {
        "score": total,
        "subtotal": round(subtotal, 2),
        "dependencyPenalty": dependency_penalty,
        "dependencyCount": len(dependencies),
        "factors": [factor.as_dict() for factor in explained],
        "formula": (
            "impact*30 + confidence*20 + urgency*20 + effort*15 + timeToLearn*10 + cost*5 "
            "- min(dependencies, 5), clamped to 0-100"
        ),
        "notes": "Deterministic from recorded fields; lower effort, cost and time to learn score higher.",
    }


def score_strategy(strategy) -> int:
    """0-100 priority score for a strategy, from recorded fields only."""
    return explain_strategy(strategy)["score"]


def explain_experiment(
    *,
    strategy_priority: int,
    effort: int | None = 3,
    cost: int | None = 3,
    time_to_learn_days: int | None = 30,
) -> dict:
    """Experiment priority: inherits its strategy's score, adjusted by design.

    Effort, cost and time to learn are the experiment-level costs of finding
    out whether the strategy works, so they shift priority down when they are
    high and up when they are low.
    """
    effort_adj = round((3 - _scale_1_5(effort, 3) * 4) * 3)  # -9..+9
    cost_adj = round((3 - _scale_1_5(cost, 3) * 4) * 1.5)  # -4.5..+4.5
    time_adj = round(_time_factor(time_to_learn_days) * 5)  # 0..5
    total = max(0, min(100, round(strategy_priority + effort_adj + cost_adj + time_adj)))
    return {
        "score": total,
        "strategyPriority": strategy_priority,
        "adjustments": {"effort": effort_adj, "cost": cost_adj, "timeToLearn": time_adj},
        "formula": "strategy priority + effort adjustment + cost adjustment + time-to-learn adjustment, clamped to 0-100",
    }


def score_experiment(
    *,
    strategy_priority: int,
    effort: int | None = 3,
    cost: int | None = 3,
    time_to_learn_days: int | None = 30,
) -> int:
    return explain_experiment(
        strategy_priority=strategy_priority,
        effort=effort,
        cost=cost,
        time_to_learn_days=time_to_learn_days,
    )["score"]
