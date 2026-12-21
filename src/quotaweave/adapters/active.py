"""Contracts and bounded retry metadata for explicitly invoked active checks."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from enum import StrEnum
from typing import Protocol

from quotaweave.domain.evidence import Evidence


class CheckState(StrEnum):
    """Normalized result of a provider check attempt."""

    SUCCESS = "success"
    AUTH_FAILURE = "auth_failure"
    UNSUPPORTED = "unsupported"
    TEMPORARILY_UNAVAILABLE = "temporarily_unavailable"
    INVALID_RESPONSE = "invalid_response"


@dataclass(frozen=True, slots=True)
class ActiveCheckResult:
    """Evidence or a typed non-evidence result; secrets are never included."""

    provider: str
    state: CheckState
    evidence: tuple[Evidence, ...] = ()
    retry_after: timedelta | None = None
    reason: str = ""

    def __post_init__(self) -> None:
        if not self.provider.strip():
            raise ValueError("provider cannot be empty")
        if self.retry_after is not None and self.retry_after < timedelta(0):
            raise ValueError("retry_after cannot be negative")
        if self.state == CheckState.SUCCESS and not self.evidence:
            raise ValueError("successful checks must return evidence")
        if self.state != CheckState.SUCCESS and self.evidence:
            raise ValueError("failed checks cannot return evidence")


class ActiveProviderAdapter(Protocol):
    """Parse an explicitly requested provider check response, without transport."""

    def parse_response(
        self,
        payload: object,
        *,
        scope_id: str,
        profile_id: str | None,
        collected_at: datetime,
    ) -> ActiveCheckResult:
        """Return normalized evidence or a safe typed outcome."""


class PassiveObservationAdapter(Protocol):
    """Adapter for caller-supplied response metadata, without network access."""

    def observe_evidence(
        self,
        headers: Mapping[str, str],
        observed_at: datetime,
        *,
        scope_id: str,
        profile_id: str | None = None,
    ) -> tuple[Evidence, ...]:
        """Convert response metadata into immutable scoped evidence."""


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Small bounded retry policy; callers own sleeping and HTTP transport."""

    max_attempts: int = 3
    base_delay: timedelta = timedelta(seconds=1)
    max_delay: timedelta = timedelta(seconds=30)

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least one")
        if self.base_delay < timedelta(0) or self.max_delay < self.base_delay:
            raise ValueError("retry delays must be non-negative and ordered")

    def delay_for(self, retry_number: int, retry_after: timedelta | None = None) -> timedelta:
        """Return capped exponential delay, respecting a provider Retry-After floor."""
        if retry_number < 1 or retry_number >= self.max_attempts:
            raise ValueError("retry_number must identify a remaining retry")
        exponential = min(self.base_delay * (2 ** (retry_number - 1)), self.max_delay)
        requested = max(exponential, retry_after or timedelta(0))
        return min(requested, self.max_delay)

    @staticmethod
    def should_retry(state: CheckState) -> bool:
        """Authentication and invalid-response errors are not retryable."""
        return state == CheckState.TEMPORARILY_UNAVAILABLE


def normalize_http_failure(
    provider: str,
    status_code: int,
    *,
    retry_after: str | None = None,
    now: datetime | None = None,
) -> ActiveCheckResult:
    """Map an HTTP failure to a safe result without retaining response content."""
    if not provider.strip():
        raise ValueError("provider cannot be empty")
    if status_code < 400 or status_code > 599:
        raise ValueError("status_code must be an HTTP error status")
    delay = _parse_retry_after(retry_after, now or datetime.now(UTC))
    if status_code in (401, 403):
        return ActiveCheckResult(
            provider, CheckState.AUTH_FAILURE, reason="provider rejected authorization"
        )
    if status_code == 404:
        return ActiveCheckResult(
            provider, CheckState.UNSUPPORTED, reason="provider endpoint was not found"
        )
    if status_code in (408, 425, 429) or status_code >= 500:
        return ActiveCheckResult(
            provider,
            CheckState.TEMPORARILY_UNAVAILABLE,
            retry_after=delay,
            reason="provider temporarily rejected or could not serve the request",
        )
    return ActiveCheckResult(
        provider, CheckState.INVALID_RESPONSE, reason="provider rejected the request"
    )


def _parse_retry_after(value: str | None, now: datetime) -> timedelta | None:
    if value is None:
        return None
    text = value.strip()
    try:
        seconds = int(text)
    except ValueError:
        try:
            date = parsedate_to_datetime(text)
        except (TypeError, ValueError, OverflowError):
            return None
        if date.utcoffset() is None or now.utcoffset() is None:
            return None
        seconds = int((date.astimezone(UTC) - now.astimezone(UTC)).total_seconds())
    # The retry policy applies a much smaller configured cap. This parser cap
    # also prevents malformed/extreme headers from overflowing timedelta.
    return timedelta(seconds=min(max(0, seconds), 7 * 24 * 60 * 60))
