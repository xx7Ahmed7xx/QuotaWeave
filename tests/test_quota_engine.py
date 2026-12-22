from datetime import UTC, datetime, timedelta, timezone, tzinfo

import pytest

from quotaweave.core.engine import QuotaEngine
from quotaweave.domain.models import ObservationSource, QuotaStatus
from quotaweave.storage.contract import SaveDisposition
from quotaweave.storage.memory import InMemoryStorage


def make_status(
    provider: str = "groq",
    resource: str = "requests_per_day",
) -> QuotaStatus:
    now = datetime.now(UTC)

    return QuotaStatus(
        provider=provider,
        resource=resource,
        limit=1000,
        used=250,
        unit="requests",
        observed_at=now,
        reset_at=now + timedelta(hours=12),
        source=ObservationSource.PROVIDER_REPORTED,
        confidence=1.0,
    )


def test_remaining_capacity():
    status = make_status()

    assert status.remaining == 750
    assert status.overage == 0


def test_utilization():
    status = make_status()

    assert status.utilization == 0.25


def test_engine_records_and_retrieves_status():
    engine = QuotaEngine()
    status = make_status()

    engine.record(status)

    retrieved = engine.get_status("groq", "requests_per_day")

    assert retrieved == status


def test_storage_lookup_is_case_insensitive():
    engine = QuotaEngine()
    engine.record(make_status())

    assert engine.get_status("GROQ", "REQUESTS_PER_DAY") is not None


def test_engine_lists_statuses():
    engine = QuotaEngine()
    engine.record(make_status())
    engine.record(make_status("openrouter", "daily_requests"))

    assert len(engine.list_statuses()) == 2


def test_negative_limit_is_rejected():
    with pytest.raises(ValueError, match="limit cannot be negative"):
        QuotaStatus(
            provider="groq",
            resource="requests",
            limit=-1,
            used=0,
            unit="requests",
            observed_at=datetime.now(UTC),
            source=ObservationSource.UNKNOWN,
            confidence=0.0,
        )


def test_confidence_validation():
    with pytest.raises(ValueError, match="confidence"):
        QuotaStatus(
            provider="groq",
            resource="requests",
            limit=10,
            used=0,
            unit="requests",
            observed_at=datetime.now(UTC),
            source=ObservationSource.UNKNOWN,
            confidence=1.5,
        )


def test_naive_timestamp_is_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        QuotaStatus(
            provider="groq",
            resource="requests",
            limit=10,
            used=0,
            unit="requests",
            observed_at=datetime.now(),
            source=ObservationSource.UNKNOWN,
            confidence=0.5,
        )


def test_zero_limit_utilization():
    status = QuotaStatus(
        provider="groq",
        resource="requests",
        limit=0,
        used=0,
        unit="requests",
        observed_at=datetime.now(UTC),
        source=ObservationSource.UNKNOWN,
        confidence=0.0,
    )

    assert status.utilization == 0.0
    assert status.remaining == 0


def test_positive_usage_with_zero_limit_has_undefined_utilization():
    status = QuotaStatus(
        provider="p", resource="r", limit=0, used=1, unit="requests",
        observed_at=datetime.now(UTC), source=ObservationSource.PROVIDER_REPORTED,
        confidence=1,
    )
    assert status.utilization is None
    assert status.overage == 1


@pytest.mark.parametrize("field", ["limit", "used"])
@pytest.mark.parametrize("value", [1.5, True])
def test_quota_counts_require_non_boolean_integers(field, value):
    values = dict(
        provider="p", resource="r", limit=10, used=2, unit="requests",
        observed_at=datetime.now(UTC), source=ObservationSource.UNKNOWN, confidence=0.5,
    )
    values[field] = value
    with pytest.raises(ValueError, match=f"{field} must be an integer"):
        QuotaStatus(**values)


def test_over_limit_values_are_preserved():
    status = QuotaStatus(
        provider="groq",
        resource="requests",
        limit=10,
        used=13,
        unit="requests",
        observed_at=datetime.now(UTC),
        source=ObservationSource.PROVIDER_REPORTED,
        confidence=1.0,
    )
    assert status.limit == 10
    assert status.used == 13
    assert status.remaining == 0
    assert status.overage == 3


@pytest.mark.parametrize("limit,used", [(-1, 0), (0, -1)])
def test_negative_values_are_rejected(limit, used):
    with pytest.raises(ValueError):
        QuotaStatus("p", "r", limit, used, "u", datetime.now(UTC), ObservationSource.UNKNOWN, 0)


@pytest.mark.parametrize("value", ["", "   "])
@pytest.mark.parametrize("field", ["provider", "resource", "unit"])
def test_empty_identifiers_and_units_are_rejected(field, value):
    values = dict(
        provider="p",
        resource="r",
        limit=1,
        used=0,
        unit="u",
        observed_at=datetime.now(UTC),
        source=ObservationSource.UNKNOWN,
        confidence=0,
    )
    values[field] = value
    with pytest.raises(ValueError):
        QuotaStatus(**values)


def test_identifiers_are_normalized():
    status = QuotaStatus(
        "  GROB  ",
        " Daily_Requests ",
        1,
        0,
        " requests ",
        datetime.now(UTC),
        ObservationSource.UNKNOWN,
        0,
    )
    assert (status.provider, status.resource, status.unit) == ("grob", "daily_requests", "requests")


def test_non_aware_timestamp_is_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        QuotaStatus("p", "r", 1, 0, "u", datetime.now(), ObservationSource.UNKNOWN, 0)


def test_timestamp_with_unusable_utc_offset_is_rejected():
    class UnusableOffset(tzinfo):
        def utcoffset(self, dt):
            return None

    invalid = datetime(2025, 1, 1, tzinfo=UnusableOffset())
    with pytest.raises(ValueError, match="timezone-aware"):
        QuotaStatus("p", "r", 1, 0, "u", invalid, ObservationSource.UNKNOWN, 0)


def test_timezone_offsets_are_accepted_and_compared_by_instant():
    base = datetime(2025, 1, 1, tzinfo=UTC)
    offset = timezone(timedelta(hours=5))
    engine = QuotaEngine()
    engine.record(make_status_at(base, used=1))
    result = engine.record(make_status_at(base.astimezone(offset), used=2))
    assert result.disposition == SaveDisposition.ACCEPTED  # deterministic tie-break
    assert engine.get_status("groq", "requests_per_day").used == 2


def make_status_at(
    observed_at,
    used,
    source=ObservationSource.OBSERVED,
    confidence=0.5,
    provider="groq",
    resource="requests_per_day",
):
    return QuotaStatus(provider, resource, 1000, used, "requests", observed_at, source, confidence)


def test_older_observation_is_retained():
    engine = QuotaEngine()
    newer = datetime(2025, 1, 2, tzinfo=UTC)
    engine.record(make_status_at(newer, 2))
    result = engine.record(make_status_at(newer - timedelta(days=1), 1))
    assert result.disposition == SaveDisposition.RETAINED
    assert "older" in result.reason
    assert engine.get_status("groq", "requests_per_day").used == 2


def test_equal_timestamps_use_confidence_then_stable_tie_break():
    engine = QuotaEngine()
    timestamp = datetime(2025, 1, 2, tzinfo=UTC)
    engine.record(make_status_at(timestamp, 2, confidence=0.4))
    result = engine.record(make_status_at(timestamp, 3, confidence=0.8))
    assert result.disposition == SaveDisposition.ACCEPTED
    assert engine.get_status("groq", "requests_per_day").used == 3
    assert (
        engine.record(make_status_at(timestamp, 3, confidence=0.8)).disposition
        == SaveDisposition.UNCHANGED
    )


def test_provider_reported_status_is_not_replaced_by_newer_estimate():
    engine = QuotaEngine()
    timestamp = datetime(2025, 1, 1, tzinfo=UTC)
    engine.record(make_status_at(timestamp, 5, ObservationSource.PROVIDER_REPORTED, 0.7))
    result = engine.record(
        make_status_at(timestamp + timedelta(days=1), 9, ObservationSource.ESTIMATED, 1)
    )
    assert result.disposition == SaveDisposition.RETAINED
    assert engine.get_status("groq", "requests_per_day").used == 5


def test_multiple_providers_and_resources_are_independent():
    engine = QuotaEngine()
    engine.record(make_status_at(datetime.now(UTC), 1, provider="a", resource="x"))
    engine.record(make_status_at(datetime.now(UTC), 2, provider="a", resource="y"))
    engine.record(make_status_at(datetime.now(UTC), 3, provider="b", resource="x"))
    assert len(engine.list_statuses()) == 3


def test_falsey_custom_storage_is_preserved():
    class FalseyStorage(InMemoryStorage):
        def __bool__(self):
            return False

    storage = FalseyStorage()
    engine = QuotaEngine(storage)
    assert engine.storage is storage
