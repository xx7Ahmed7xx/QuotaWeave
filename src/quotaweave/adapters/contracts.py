"""Provider adapter protocol and normalized outcome types."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from quotaweave.domain.models import QuotaStatus


class AdapterErrorCode(StrEnum):
    """Stable categories for adapter parsing and validation failures."""

    NO_QUOTA_DATA = "no_quota_data"
    INCOMPLETE_QUOTA_DATA = "incomplete_quota_data"
    INVALID_HEADER = "invalid_header"
    INVALID_OBSERVED_AT = "invalid_observed_at"
    INVALID_RESET = "invalid_reset"


class AdapterError(ValueError):
    """Normalized adapter failure that does not include raw header values."""

    def __init__(
        self,
        code: AdapterErrorCode,
        provider: str,
        message: str,
        resource: str | None = None,
    ) -> None:
        self.code = code
        self.provider = provider
        self.resource = resource
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class AdapterResult:
    """Normalized observations returned from one provider response."""

    provider: str
    observations: tuple[QuotaStatus, ...]


class QuotaProviderAdapter(Protocol):
    """Transport-independent parser for provider quota observations."""

    def observe(self, headers: Mapping[str, str], observed_at: datetime) -> AdapterResult:
        """Parse one response's headers; perform no network or credential handling."""
