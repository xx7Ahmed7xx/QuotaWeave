from datetime import datetime, timedelta, timezone

from quotaweave.core.engine import QuotaEngine
from quotaweave.domain.models import ObservationSource, QuotaStatus

engine = QuotaEngine()

now = datetime.now(timezone.utc)

engine.record(
    QuotaStatus(
        provider="groq",
        resource="requests_per_day",
        limit=1000,
        used=250,
        unit="requests",
        observed_at=now,
        reset_at=now + timedelta(hours=12),
        source=ObservationSource.PROVIDER_REPORTED,
        confidence=1.0,
    )
)

status = engine.get_status("groq", "requests_per_day")

print(f"Provider: {status.provider}")
print(f"Remaining: {status.remaining} {status.unit}")
print(f"Utilization: {status.utilization:.1%}")
print(f"Source: {status.source.value}")