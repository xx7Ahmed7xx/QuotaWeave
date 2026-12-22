from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from quotaweave.domain.evidence import (
    Assessment,
    AssessmentState,
    CollectionMethod,
    Evidence,
    EvidenceKind,
    Measurement,
    MeasurementKind,
    assess_evidence,
    evaluate_freshness,
)


def make_evidence(**changes):
    values = {
        "provider": " OpenAI ",
        "resource": " model:GPT-test ",
        "scope_id": " Project:abc ",
        "kind": EvidenceKind.PROVIDER_REPORTED,
        "method": CollectionMethod.ACTIVE_API,
        "observed_at": datetime(2025, 1, 1, tzinfo=UTC),
        "collected_at": datetime(2025, 1, 1, tzinfo=UTC),
        "confidence": 1.0,
        "measurements": (Measurement("rpm", MeasurementKind.LIMIT, "requests", 60),),
        "profile_id": "main",
        "provenance": "https://api.example.test/v1/limits",
    }
    values.update(changes)
    return Evidence(**values)


def test_evidence_normalizes_identifiers_and_keeps_partial_measurements():
    value = make_evidence(measurements=(Measurement("tokens", MeasurementKind.LIMIT, "tokens"),))
    assert value.provider == "openai"
    assert value.resource == "model:gpt-test"
    assert value.scope_id == "Project:abc"
    assert value.measurements[0].value is None


def test_measurement_preserves_decimal_and_temporal_semantics():
    measurement = Measurement(
        "tokens", MeasurementKind.USED, "tokens", Decimal("2.50"), 60,
        datetime(2025, 1, 1, 0, 1, tzinfo=UTC),
    )
    assert measurement.value == Decimal("2.50")
    assert measurement.window_seconds == 60


@pytest.mark.parametrize(
    "changes",
    [
        {"provider": " "},
        {"resource": " "},
        {"scope_id": " "},
        {"observed_at": datetime(2025, 1, 1)},
        {"collected_at": datetime(2025, 1, 1)},
        {"confidence": 1.1},
        {"provenance": "https://user:secret@example.test/path"},
    ],
)
def test_evidence_rejects_invalid_identifiers_timestamps_and_provenance(changes):
    with pytest.raises(ValueError):
        make_evidence(**changes)


def test_evidence_rejects_credential_shaped_scope_and_provenance():
    with pytest.raises(ValueError, match="scope_id"):
        make_evidence(scope_id="sk-proj-abcdefghijklmnop")
    with pytest.raises(ValueError, match="provenance"):
        make_evidence(provenance="Bearer test-only-placeholder")
    with pytest.raises(ValueError, match="measurement metadata"):
        make_evidence(
            measurements=(
                Measurement(
                    "Bearer test-only-placeholder", MeasurementKind.USED, "tokens", 1
                ),
            )
        )


def test_equivalent_timezone_offsets_have_same_stable_identity():
    first = make_evidence()
    second = make_evidence(
        observed_at=datetime(2025, 1, 1, 5, tzinfo=timezone(timedelta(hours=5))),
        collected_at=datetime(2025, 1, 1, 5, tzinfo=timezone(timedelta(hours=5))),
    )
    assert first.identity == second.identity


def test_evidence_identity_changes_when_any_measurement_changes():
    first = make_evidence()
    second = make_evidence(
        measurements=(Measurement("rpm", MeasurementKind.LIMIT, "requests", 61),)
    )
    assert first.identity != second.identity


def test_freshness_is_policy_based_and_does_not_mutate_evidence():
    evidence = make_evidence()
    result = evaluate_freshness(
        evidence,
        now=datetime(2025, 1, 1, 0, 5, tzinfo=UTC),
        max_age=timedelta(minutes=1),
    )
    assert result.stale is True
    assert evidence.kind == EvidenceKind.PROVIDER_REPORTED


def test_assessment_requires_explanation_and_normalizes_key():
    value = Assessment(
        " OpenAI ", " Model:X ", " Project:1 ", AssessmentState.UNKNOWN, (),
        "no current evidence", datetime(2025, 1, 1, tzinfo=UTC),
    )
    assert (value.provider, value.resource, value.scope_id) == (
        "openai", "model:x", "Project:1"
    )
    with pytest.raises(ValueError, match="reason"):
        Assessment(
            "p", "r", "s", AssessmentState.UNKNOWN, (), " ",
            datetime(2025, 1, 1, tzinfo=UTC),
        )


def test_assessment_requires_usage_before_reporting_available_capacity():
    value = make_evidence(
        measurements=(Measurement("rpm", MeasurementKind.LIMIT, "requests", 60),)
    )
    result = assess_evidence(
        [value], now=datetime(2025, 1, 1, tzinfo=UTC), max_age=timedelta(hours=1)
    )
    assert result.state == AssessmentState.UNKNOWN
    assert "not contain enough" in result.reason


@pytest.mark.parametrize(
    ("used", "expected"),
    [
        (95, AssessmentState.LIMITED),
        (100, AssessmentState.EXHAUSTED),
        (105, AssessmentState.EXHAUSTED),
    ],
)
def test_assessment_derives_remaining_without_changing_measurements(used, expected):
    evidence = make_evidence(
        measurements=(
            Measurement("limit", MeasurementKind.LIMIT, "requests", 100),
            Measurement("used", MeasurementKind.USED, "requests", used),
        )
    )
    result = assess_evidence(
        [evidence], now=datetime(2025, 1, 1, tzinfo=UTC), max_age=timedelta(hours=1)
    )
    assert result.state == expected
    assert evidence.measurements[0].value == 100


def test_assessment_selects_provider_authority_before_newer_estimate():
    provider = make_evidence(
        collected_at=datetime(2025, 1, 1, tzinfo=UTC),
        measurements=(Measurement("remaining", MeasurementKind.REMAINING, "requests", 7),),
    )
    estimate = make_evidence(
        kind=EvidenceKind.ESTIMATED,
        observed_at=datetime(2025, 1, 2, tzinfo=UTC),
        collected_at=datetime(2025, 1, 2, tzinfo=UTC),
        measurements=(Measurement("remaining", MeasurementKind.REMAINING, "requests", 0),),
    )
    result = assess_evidence(
        [estimate, provider], now=datetime(2025, 1, 2, tzinfo=UTC), max_age=timedelta(days=5)
    )
    assert result.state == AssessmentState.AVAILABLE
    assert result.evidence_ids == (provider.identity,)


def test_equal_rank_evidence_uses_stable_identity_independent_of_order():
    first = make_evidence(
        measurements=(Measurement("remaining", MeasurementKind.REMAINING, "requests", 2),)
    )
    second = make_evidence(
        measurements=(Measurement("remaining", MeasurementKind.REMAINING, "requests", 8),)
    )
    kwargs = {"now": datetime(2025, 1, 1, tzinfo=UTC), "max_age": timedelta(hours=1)}
    forward = assess_evidence([first, second], **kwargs)
    reverse = assess_evidence([second, first], **kwargs)
    assert forward.evidence_ids == reverse.evidence_ids
    assert forward.state == reverse.state


def test_assessment_applies_freshness_after_authority_selection():
    evidence = make_evidence(
        measurements=(Measurement("remaining", MeasurementKind.REMAINING, "requests", 8),)
    )
    result = assess_evidence(
        [evidence], now=datetime(2025, 1, 2, tzinfo=UTC), max_age=timedelta(minutes=1)
    )
    assert result.state == AssessmentState.STALE


def test_assessment_rejects_remaining_above_configured_limit():
    evidence = make_evidence(
        measurements=(
            Measurement("limit", MeasurementKind.LIMIT, "requests", 10),
            Measurement("remaining", MeasurementKind.REMAINING, "requests", 11),
        )
    )
    result = assess_evidence(
        [evidence], now=datetime(2025, 1, 1, tzinfo=UTC), max_age=timedelta(hours=1)
    )
    assert result.state == AssessmentState.UNKNOWN
    assert "inconsistent" in result.reason


def test_dashboard_derived_source_remains_distinct_and_can_be_assessed():
    evidence = make_evidence(
        kind=EvidenceKind.DASHBOARD_DERIVED,
        method=CollectionMethod.DASHBOARD,
        measurements=(Measurement("remaining", MeasurementKind.REMAINING, "requests", 5),),
    )
    result = assess_evidence(
        [evidence], now=datetime(2025, 1, 1, tzinfo=UTC), max_age=timedelta(hours=1)
    )
    assert evidence.kind == EvidenceKind.DASHBOARD_DERIVED
    assert result.state == AssessmentState.AVAILABLE
