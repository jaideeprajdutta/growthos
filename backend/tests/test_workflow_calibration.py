"""Stage 4 calibration: evidence-bounded, deterministic, explainable."""

from types import SimpleNamespace

from app.workflows import calibration


def finding(**overrides):
    values = dict(
        category="confirmed_issue",
        confidence=0.6,
        severity=4,
        metadata_json={"impact": 4, "urgency": 4, "effort": 3},
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def evidence(statement="A recorded operational fact.", url="https://independent.example/report"):
    return SimpleNamespace(source_url=url, extracted_statement=statement)


def calibrate(model=None, category="process_gap", item=None, cited=None, dependencies=None):
    return calibration.calibrate_finding_inputs(
        model_inputs=model
        or {
            "impact": 5,
            "urgency": 5,
            "frequency_scale": 5,
            "confidence": 1.0,
            "effort": 5,
            "time_to_validate_days": 30,
        },
        category=category,
        diagnostic_finding=item,
        cited_evidence=cited if cited is not None else [evidence()],
        dependencies=dependencies if dependencies is not None else [],
        company_website="https://example.com",
    )


def test_diagnosis_metadata_anchors_impact_urgency_effort():
    result = calibrate(item=finding())
    assert (result["impact"], result["urgency"], result["effort"]) == (4, 4, 3)
    assert result["calibration"]["sources"]["impact"] == "diagnosis"


def test_model_maxima_are_preserved_but_not_used():
    high = calibrate(model={"impact": 5, "urgency": 5, "frequency_scale": 5, "confidence": 1.0, "effort": 5, "time_to_validate_days": 30})
    low = calibrate(model={"impact": 1, "urgency": 1, "frequency_scale": 1, "confidence": 0.1, "effort": 1, "time_to_validate_days": 30})
    assert high["impact"] == low["impact"]
    assert high["urgency"] == low["urgency"]
    assert high["effort"] == low["effort"]
    assert high["confidence"] == low["confidence"]
    assert high["calibration"]["modelInputs"]["impact"] == 5
    assert low["calibration"]["modelInputs"]["impact"] == 1


def test_missing_diagnosis_uses_documented_category_defaults():
    gap = calibrate(item=None, category="process_gap", cited=[])
    unknown = calibrate(item=None, category="unclear_ownership", cited=[])
    assert (gap["impact"], gap["urgency"], gap["effort"]) == (4, 3, 3)
    assert (unknown["impact"], unknown["urgency"], unknown["effort"]) == (3, 3, 2)
    assert gap["calibration"]["sources"]["impact"] == "category-default"


def test_frequency_is_capped_without_evidenced_numbers():
    result = calibrate(cited=[evidence("The team handles requests manually.")])
    assert result["frequency_scale"] == 2
    assert "capped at 2" in result["calibration"]["frequencyBasis"]


def test_frequency_can_rise_with_evidenced_numbers_but_never_five():
    result = calibrate(cited=[evidence("The team processes 400 requests per week.")])
    assert result["frequency_scale"] == 4
    assert "bounded to 4" in result["calibration"]["frequencyBasis"]


def test_confidence_is_evidence_weighted_and_capped():
    result = calibrate(
        item=finding(confidence=0.95),
        cited=[
            evidence(url="https://one.example/a"),
            evidence(url="https://two.example/b"),
            evidence(url="https://three.example/c"),
        ],
    )
    assert result["confidence"] == calibration.MAX_CONFIDENCE


def test_dependencies_raise_effort():
    without = calibrate(dependencies=[])
    with_many = calibrate(dependencies=["a", "b", "c"])
    assert with_many["effort"] == min(5, without["effort"] + 1)


def test_calibration_is_deterministic():
    assert calibrate() == calibrate()
