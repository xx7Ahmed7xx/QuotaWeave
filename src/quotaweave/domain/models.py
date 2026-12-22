"""Provider-independent quota domain models."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class ObservationSource(StrEnum):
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
        if type(self.limit) is not int:
            raise ValueError("limit must be an integer")
        if type(self.used) is not int:
            raise ValueError("used must be an integer")
        if not self.provider.strip():
            raise ValueError("provider cannot be empty")

        if not self.resource.strip():
            raise ValueError("resource cannot be empty")

        if self.limit < 0:
            raise ValueError("limit cannot be negative")

        if self.used < 0:
            raise ValueError("used cannot be negative")

        if not self.unit.strip():
            raise ValueError("unit cannot be empty")

        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")

        if self.observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware")

        if self.reset_at is not None and self.reset_at.utcoffset() is None:
            raise ValueError("reset_at must be timezone-aware")

        object.__setattr__(self, "provider", self.provider.strip().casefold())
        object.__setattr__(self, "resource", self.resource.strip().casefold())
        object.__setattr__(self, "unit", self.unit.strip())

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.used)

    @property
    def overage(self) -> int:
        return max(0, self.used - self.limit)

    @property
    def utilization(self) -> float | None:
        if self.limit == 0:
            return 0.0 if self.used == 0 else None

        return self.used / self.limit
