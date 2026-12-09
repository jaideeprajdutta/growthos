"""Stage 4 deterministic prioritisation tests."""

from app.workflows import scoring


BASE = dict(
    impact=3,
    confidence=0.5,
    urgency=3,
    frequency_scale=2,
    effort=3,
    time_to_validate_days=14,
    dependency_count=0,
)


def test_score_is_deterministic_and_bounded():
    first = scoring.score_finding(**BASE)
    second = scoring.score_finding(**BASE)
    assert first == second
    assert 0 <= first <= 100


def test_better_inputs_score_higher():
    strong = scoring.score_finding(
        **{**BASE, "impact": 5, "confidence": 0.9, "urgency": 5, "frequency_scale": 4, "effort": 1, "time_to_validate_days": 7}
    )
    weak = scoring.score_finding(
        **{**BASE, "impact": 1, "confidence": 0.1, "urgency": 1, "frequency_scale": 1, "effort": 5, "time_to_validate_days": 90}
    )
    assert strong > weak


def test_dependencies_reduce_score_and_are_capped():
    none = scoring.score_finding(**{**BASE, "dependency_count": 0})
    three = scoring.score_finding(**{**BASE, "dependency_count": 3})
    ten = scoring.score_finding(**{**BASE, "dependency_count": 10})
    assert none > three
    assert three > ten
    assert ten == scoring.score_finding(**{**BASE, "dependency_count": 5})


def test_breakdown_explains_every_factor():
    breakdown = scoring.explain_finding(**BASE)
    assert breakdown["score"] == round(sum(factor["points"] for factor in breakdown["factors"]))
    assert sum(factor["weight"] for factor in breakdown["factors"]) == 100
    assert [factor["label"] for factor in breakdown["factors"]] == [
        "Impact",
        "Confidence",
        "Urgency",
        "Frequency / scale",
        "Effort (inverted)",
        "Time to validate (inverted)",
        "Low dependencies",
    ]
    assert all(0 <= factor["normalised"] <= 1 for factor in breakdown["factors"])


def test_weights_are_configurable_constants():
    assert sum(scoring.WEIGHTS.values()) == 100
    assert scoring.WEIGHTS["impact"] == 30
