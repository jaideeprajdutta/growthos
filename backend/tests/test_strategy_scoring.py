"""Stage 3 deterministic prioritisation tests."""

from types import SimpleNamespace

from app.strategies import scoring


def strategy(**overrides):
    values = dict(
        impact=3,
        confidence=0.5,
        urgency=3,
        effort=3,
        cost=3,
        time_to_learn_days=30,
        dependencies=[],
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def test_score_is_deterministic_and_bounded():
    item = strategy(impact=5, confidence=0.9, urgency=5, effort=1, cost=1, time_to_learn_days=7)
    first = scoring.score_strategy(item)
    second = scoring.score_strategy(item)
    assert first == second
    assert 0 <= first <= 100
    assert first > 80


def test_better_inputs_score_higher():
    strong = scoring.score_strategy(strategy(impact=5, confidence=0.9, urgency=5, effort=1, cost=1, time_to_learn_days=7))
    weak = scoring.score_strategy(strategy(impact=1, confidence=0.1, urgency=1, effort=5, cost=5, time_to_learn_days=90))
    assert strong > weak


def test_dependencies_reduce_score_but_are_capped():
    none = scoring.score_strategy(strategy(dependencies=[]))
    three = scoring.score_strategy(strategy(dependencies=["a", "b", "c"]))
    ten = scoring.score_strategy(strategy(dependencies=[str(index) for index in range(10)]))
    assert none - three == 3
    assert none - ten == scoring.MAX_DEPENDENCY_PENALTY


def test_breakdown_is_explainable_and_adds_up():
    breakdown = scoring.explain_strategy(strategy(impact=4, confidence=0.6, dependencies=["a"]))
    assert breakdown["score"] == round(breakdown["subtotal"] - breakdown["dependencyPenalty"])
    assert [factor["label"] for factor in breakdown["factors"]] == [
        "Impact",
        "Confidence",
        "Urgency",
        "Effort (inverted)",
        "Time to learn (inverted)",
        "Cost (inverted)",
    ]
    assert sum(factor["weight"] for factor in breakdown["factors"]) == 100
    assert all(0 <= factor["normalised"] <= 1 for factor in breakdown["factors"])


def test_weights_are_configurable_constants():
    assert sum(scoring.WEIGHTS.values()) == 100
    assert scoring.WEIGHTS["impact"] == 30


def test_experiment_priority_inherits_strategy_and_penalises_friction():
    cheap = scoring.score_experiment(strategy_priority=60, effort=1, cost=1, time_to_learn_days=7)
    costly = scoring.score_experiment(strategy_priority=60, effort=5, cost=5, time_to_learn_days=90)
    assert cheap > costly
    explanation = scoring.explain_experiment(strategy_priority=60, effort=1, cost=1, time_to_learn_days=7)
    assert explanation["strategyPriority"] == 60
    assert explanation["score"] == cheap
    assert 0 <= cheap <= 100
