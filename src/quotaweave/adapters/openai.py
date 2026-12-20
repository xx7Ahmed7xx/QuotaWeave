"""OpenAI API rate-limit response-header adapter."""

import re
from collections.abc import Mapping
from datetime import datetime, timedelta

from quotaweave.adapters.contracts import AdapterError, AdapterErrorCode, AdapterResult
from quotaweave.domain.models import ObservationSource, QuotaStatus

_DIMENSIONS = (
    ("requests", "requests_per_window", "requests"),
    ("tokens", "tokens_per_window", "tokens"),
    ("project-tokens", "project_tokens_per_window", "tokens"),
)
_DURATION_PART = re.compile(r"(?P<amount>\d+(?:\.\d+)?)(?P<unit>ms|s|m|h)")
_INTEGER = re.compile(r"-?\d+")
_UNSIGNED_INTEGER = re.compile(r"\d+")


class OpenAIRateLimitAdapter:
    """Convert documented OpenAI rate-limit headers into quota observations.

    This adapter consumes a response header mapping and timestamp only. The
    caller owns HTTP transport, authentication, retry policy, and response
    lifecycle.
    """

    def __init__(self, provider: str = "openai") -> None:
        if not provider.strip():
            raise ValueError("provider cannot be empty")
        self.provider = provider.strip().casefold()

    def observe(self, headers: Mapping[str, str], observed_at: datetime) -> AdapterResult:
        """Parse available request, token, and project-token rate dimensions."""
        if observed_at.utcoffset() is None:
            raise AdapterError(
                AdapterErrorCode.INVALID_OBSERVED_AT,
                self.provider,
                "observed_at must have a usable UTC offset",
            )

        normalized = {name.casefold(): value for name, value in headers.items()}
        observations: list[QuotaStatus] = []
        saw_known_header = False

        for suffix, resource, unit in _DIMENSIONS:
            limit_name = f"x-ratelimit-limit-{suffix}"
            remaining_name = f"x-ratelimit-remaining-{suffix}"
            reset_name = f"x-ratelimit-reset-{suffix}"
            has_limit = limit_name in normalized
            has_remaining = remaining_name in normalized
            has_reset = reset_name in normalized
            saw_known_header = saw_known_header or has_limit or has_remaining or has_reset

            if not has_limit and not has_remaining and not has_reset:
                continue
            if not has_limit or not has_remaining:
                raise AdapterError(
                    AdapterErrorCode.INCOMPLETE_QUOTA_DATA,
                    self.provider,
                    "rate-limit dimension requires both limit and remaining headers",
                    resource,
                )

            limit = self._integer(
                normalized[limit_name], limit_name, resource, allow_negative=False
            )
            remaining = self._integer(
                normalized[remaining_name], remaining_name, resource, allow_negative=True
            )
            used = limit - remaining
            if used < 0:
                raise AdapterError(
                    AdapterErrorCode.INVALID_HEADER,
                    self.provider,
                    "remaining quota exceeds its reported limit",
                    resource,
                )

            reset_at = None
            if has_reset:
                reset_at = self._reset_at(normalized[reset_name], observed_at, resource)

            observations.append(
                QuotaStatus(
                    provider=self.provider,
                    resource=resource,
                    limit=limit,
                    used=used,
                    unit=unit,
                    observed_at=observed_at,
                    reset_at=reset_at,
                    source=ObservationSource.PROVIDER_REPORTED,
                    confidence=1.0,
                )
            )

        if not observations:
            code = (
                AdapterErrorCode.INCOMPLETE_QUOTA_DATA
                if saw_known_header
                else AdapterErrorCode.NO_QUOTA_DATA
            )
            raise AdapterError(
                code,
                self.provider,
                "response contained no complete supported rate-limit dimension",
            )

        return AdapterResult(self.provider, tuple(observations))

    def _integer(
        self,
        value: str,
        header: str,
        resource: str,
        *,
        allow_negative: bool,
    ) -> int:
        if not isinstance(value, str):
            raise AdapterError(
                AdapterErrorCode.INVALID_HEADER,
                self.provider,
                f"{header} must contain an integer",
                resource,
            )
        text = value.strip()
        pattern = _INTEGER if allow_negative else _UNSIGNED_INTEGER
        if not pattern.fullmatch(text):
            raise AdapterError(
                AdapterErrorCode.INVALID_HEADER,
                self.provider,
                f"{header} must contain an integer",
                resource,
            )
        return int(text)

    def _reset_at(self, value: str, observed_at: datetime, resource: str) -> datetime:
        if not isinstance(value, str):
            raise AdapterError(
                AdapterErrorCode.INVALID_RESET,
                self.provider,
                "reset header must contain a compact duration",
                resource,
            )
        text = value.strip().casefold()
        parts = list(_DURATION_PART.finditer(text))
        if not text or "".join(part.group(0) for part in parts) != text:
            raise AdapterError(
                AdapterErrorCode.INVALID_RESET,
                self.provider,
                "reset header must be a compact duration such as 1s or 6m0s",
                resource,
            )

        factors = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}
        seconds = sum(float(part["amount"]) * factors[part["unit"]] for part in parts)
        try:
            return observed_at + timedelta(seconds=seconds)
        except OverflowError as error:
            raise AdapterError(
                AdapterErrorCode.INVALID_RESET,
                self.provider,
                "reset duration is outside the supported datetime range",
                resource,
            ) from error
