"""Stage 3 input calibration: deterministic, evidence-anchored, explainable."""

from types import SimpleNamespace

from app.strategies import calibration


def finding(**overrides):
    values = dict(
        category="confirmed_issue",
        confidence=0.6,
        severity=4,
        metadata_json={"impact": 4, "urgency": 4, "effort": 3},
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def evidence(url="https://independent.example/report", statement="A recorded fact."):
    return SimpleNamespace(source_url=url, extracted_statement=statement)


def calibrate(model=None, item=None, cited=None, dependencies=None):
    return calibration.calibrate_strategy_inputs(
        model_inputs=model or {"impact": 5, "urgency": 5, "effort": 5, "cost": 5, "confidence": 1.0},
        finding=item or finding(),
        cited_evidence=[evidence()] if cited is None else cited,
        dependencies=dependencies if dependencies is not None else ["Analytics event"],
        company_website="https://example.com",
    )


def test_diagnosis_metadata_wins_over_model_maxima():
    result = calibrate()
    assert (result["impact"], result["urgency"], result["effort"]) == (4, 4, 3)
    assert result["calibration"]["sources"]["impact"] == "diagnosis"
    assert result["calibration"]["modelInputs"]["impact"] == 5


def test_model_values_are_preserved_for_comparison_not_used():
    high = calibrate(model={"impact": 5, "urgency": 5, "effort": 5, "cost": 5, "confidence": 1.0})
    low = calibrate(model={"impact": 1, "urgency": 1, "effort": 1, "cost": 1, "confidence": 0.1})
    assert (high["impact"], high["urgency"], high["effort"], high["cost"], high["confidence"]) == (
        low["impact"],
        low["urgency"],
        low["effort"],
        low["cost"],
        low["confidence"],
    )
    assert high["calibration"]["modelInputs"] != low["calibration"]["modelInputs"]


def test_missing_metadata_falls_back_to_documented_category_defaults():
    confirmed = calibrate(item=finding(metadata_json=None, category="confirmed_issue", severity=None))
    unknown = calibrate(item=finding(metadata_json=None, category="unknown_area", severity=None))
    assert (confirmed["impact"], confirmed["urgency"], confirmed["effort"]) == (4, 4, 3)
    assert (unknown["impact"], unknown["urgency"], unknown["effort"]) == (2, 2, 2)
    assert confirmed["calibration"]["sources"]["impact"] == "category-default"


def test_calibration_is_deterministic():
    first = calibrate()
    second = calibrate()
    assert first == second


def test_cost_is_an_ordinal_from_effort_and_dependencies():
    assert calibration.derive_cost(1, []) == 1
    assert calibration.derive_cost(3, []) == 2
    assert calibration.derive_cost(3, ["a", "b"]) == 3
    assert calibration.derive_cost(5, ["a", "b"]) == 4
    # Dependencies beyond the documented bound do not inflate the level.
    assert calibration.derive_cost(5, [str(index) for index in range(10)]) == 5


def test_confidence_is_evidence_weighted_and_capped():
    # 0.95 diagnosis + 0.15 independent domains + 0.05 multiple records +
    # 0.05 confirmed issue is capped at 0.90.
    strong = calibrate(
        item=finding(confidence=0.95),
        cited=[
            evidence("https://one.example/a"),
            evidence("https://two.example/b"),
            evidence("https://three.example/c"),
        ],
    )
    assert strong["confidence"] == calibration.MAX_CONFIDENCE
    assert "capped" in strong["confidence_basis"]


def test_company_published_evidence_earns_less_confidence_than_independent():
    company_only = calibrate(cited=[evidence("https://example.com/page")])
    independent = calibrate(cited=[evidence("https://independent.example/page")])
    assert independent["confidence"] > company_only["confidence"]


def test_no_cited_evidence_lowers_confidence():
    with_evidence = calibrate(cited=[evidence()])
    without = calibrate(cited=[])
    assert without["confidence"] < with_evidence["confidence"]
    assert "no cited evidence" in without["confidence_basis"]
