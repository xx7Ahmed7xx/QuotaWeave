"""Provider-independent quota domain models."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class ObservationSource(str, Enum):
    """Origin of a quota observation."""

    PROVIDER_REPORTED = "provider_reported"
    OBSERVED = "observed"
    ESTIMATED = "estimated"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class QuotaStatus:
    """A normalized observation of a provider resource quota."""

    provider: str
    resource: str
    limit: int
    used: int
    unit: str
    observed_at: datetime
    source: ObservationSource
    confidence: float
    reset_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.provider.strip():
            raise ValueError("provider cannot be empty")

        if not self.resource.strip():
            raise ValueError("resource cannot be empty")

        if self.limit < 0:
            raise ValueError("limit cannot be negative")

        if self.used < 0:
            raise ValueError("used cannot be negative")

        if self.used > self.limit:
            raise ValueError("used cannot exceed limit")

        if not self.unit.strip():
            raise ValueError("unit cannot be empty")

        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")

        if self.observed_at.tzinfo is None:
            raise ValueError("observed_at must be timezone-aware")

        if self.reset_at is not None and self.reset_at.tzinfo is None:
            raise ValueError("reset_at must be timezone-aware")

    @property
    def remaining(self) -> int:
        return self.limit - self.used

    @property
    def utilization(self) -> float:
        if self.limit == 0:
            return 0.0

        return self.used / self.limit