from datetime import datetime, timedelta, timezone

import pytest

from quotaweave.core.engine import QuotaEngine
from quotaweave.domain.models import ObservationSource, QuotaStatus


def make_status(
    provider: str = "groq",
    resource: str = "requests_per_day",
) -> QuotaStatus:
    now = datetime.now(timezone.utc)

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
            observed_at=datetime.now(timezone.utc),
            source=ObservationSource.UNKNOWN,
            confidence=0.0,
        )


def test_used_cannot_exceed_limit():
    with pytest.raises(ValueError, match="used cannot exceed limit"):
        QuotaStatus(
            provider="groq",
            resource="requests",
            limit=10,
            used=11,
            unit="requests",
            observed_at=datetime.now(timezone.utc),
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
            observed_at=datetime.now(timezone.utc),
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
        observed_at=datetime.now(timezone.utc),
        source=ObservationSource.UNKNOWN,
        confidence=0.0,
    )

    assert status.utilization == 0.0
    assert status.remaining == 0