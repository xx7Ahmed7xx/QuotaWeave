"""Provider-independent evidence, measurement, freshness, and assessment models."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from enum import StrEnum

_CREDENTIAL_SHAPE = re.compile(
    r"(?i)(?:sk[-_][a-z0-9_-]{12,}|AIza[a-z0-9_-]{20,}|"
    r"gh[pousr]_[a-z0-9]{20,}|xox[baprs]-[a-z0-9-]{12,}|bearer\s+\S+)"
)


class EvidenceKind(StrEnum):
    """What kind of claim an evidence record makes."""

    PROVIDER_REPORTED = "provider_reported"
    PUBLISHED_POLICY = "published_policy"
    DASHBOARD_DERIVED = "dashboard_derived"
    OBSERVED = "observed"
    ESTIMATED = "estimated"
    UNKNOWN = "unknown"


class CollectionMethod(StrEnum):
    """How evidence entered the system."""

    ACTIVE_API = "active_api"
    RESPONSE_HEADER = "response_header"
    DOCUMENTATION = "documentation"
    DASHBOARD = "dashboard"
    LOCAL_CALCULATION = "local_calculation"
    MANUAL = "manual"
    LEGACY_UNKNOWN = "legacy_unknown"


class MeasurementKind(StrEnum):
    """Meaning of one numeric measurement."""

    LIMIT = "limit"
    USED = "used"
    REMAINING = "remaining"
    REQUEST_COUNT = "request_count"
    TOKEN_COUNT = "token_count"
    COST = "cost"
    CAPACITY = "capacity"
    OTHER = "other"


class AssessmentState(StrEnum):
    """A non-evidence interpretation of current evidence."""

    AVAILABLE = "available"
    LIMITED = "limited"
    EXHAUSTED = "exhausted"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"
    TEMPORARILY_UNAVAILABLE = "temporarily_unavailable"
    AUTH_FAILURE = "auth_failure"
    STALE = "stale"


@dataclass(frozen=True, slots=True)
class Measurement:
    """One optional numeric value; absent values are never inferred."""

    name: str
    kind: MeasurementKind
    unit: str
    value: Decimal | int | float | None = None
    window_seconds: int | None = None
    reset_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("measurement name and unit cannot be empty")
        if not isinstance(self.unit, str) or not self.unit.strip():
            raise ValueError("measurement name and unit cannot be empty")
        if _CREDENTIAL_SHAPE.search(self.name) or _CREDENTIAL_SHAPE.search(self.unit):
            raise ValueError("measurement metadata cannot contain credential-shaped data")
        if self.window_seconds is not None and self.window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        if self.reset_at is not None:
            _validate_timestamp(self.reset_at, "reset_at")
        if self.value is not None:
            try:
                value = Decimal(str(self.value))
            except (InvalidOperation, ValueError) as error:
                raise ValueError("measurement value must be finite numeric data") from error
            if not value.is_finite():
                raise ValueError("measurement value must be finite numeric data")
            object.__setattr__(self, "value", value)
        object.__setattr__(self, "name", self.name.strip().casefold())
        object.__setattr__(self, "unit", self.unit.strip())


@dataclass(frozen=True, slots=True)
class Evidence:
    """Immutable provider/resource evidence with zero or more measurements."""

    provider: str
    resource: str
    scope_id: str
    kind: EvidenceKind
    method: CollectionMethod
    observed_at: datetime
    collected_at: datetime
    confidence: float
    measurements: tuple[Measurement, ...] = ()
    profile_id: str | None = None
    provenance: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("provider", "resource"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} cannot be empty")
            if _CREDENTIAL_SHAPE.search(value):
                raise ValueError(f"{field_name} cannot contain credential-shaped data")
            object.__setattr__(self, field_name, value.strip().casefold())
        if not isinstance(self.scope_id, str) or not self.scope_id.strip():
            raise ValueError("scope_id cannot be empty")
        if _CREDENTIAL_SHAPE.search(self.scope_id):
            raise ValueError("scope_id cannot contain credential-shaped data")
        object.__setattr__(self, "scope_id", self.scope_id.strip())
        if self.profile_id is not None:
            if not isinstance(self.profile_id, str) or not self.profile_id.strip():
                raise ValueError("profile_id must be a non-empty string when provided")
            if _CREDENTIAL_SHAPE.search(self.profile_id):
                raise ValueError("profile_id cannot contain credential-shaped data")
        if self.provenance is not None:
            if not isinstance(self.provenance, str):
                raise ValueError("provenance must be a string or null")
            if "@" in self.provenance or "?" in self.provenance:
                raise ValueError("provenance must not contain URL userinfo or query values")
            if _CREDENTIAL_SHAPE.search(self.provenance):
                raise ValueError("provenance cannot contain credential-shaped data")
        _validate_timestamp(self.observed_at, "observed_at")
        _validate_timestamp(self.collected_at, "collected_at")
        if not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be between 0 and 1")
        names = [measurement.name for measurement in self.measurements]
        if len(names) != len(set(names)):
            raise ValueError("measurement names must be unique within evidence")

    @property
    def identity(self) -> str:
        """Stable identity for idempotent persistence, independent of TZ offset spelling."""
        payload = {
            "provider": self.provider,
            "resource": self.resource,
            "scope_id": self.scope_id,
            "profile_id": self.profile_id,
            "kind": self.kind.value,
            "method": self.method.value,
            "observed_at": _utc(self.observed_at),
            "collected_at": _utc(self.collected_at),
            "confidence": self.confidence,
            "provenance": self.provenance,
            "measurements": [
                {
                    "name": item.name,
                    "kind": item.kind.value,
                    "unit": item.unit,
                    "value": str(item.value) if item.value is not None else None,
                    "window_seconds": item.window_seconds,
                    "reset_at": _utc(item.reset_at) if item.reset_at else None,
                }
                for item in sorted(self.measurements, key=lambda measurement: measurement.name)
            ],
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Freshness:
    """Freshness evaluation that does not alter evidence authority."""

    evaluated_at: datetime
    age: timedelta
    stale: bool


def evaluate_freshness(
    evidence: Evidence, *, now: datetime, max_age: timedelta
) -> Freshness:
    """Evaluate age against an explicit caller policy."""
    _validate_timestamp(now, "now")
    if max_age < timedelta(0):
        raise ValueError("max_age cannot be negative")
    age = now.astimezone(UTC) - evidence.collected_at.astimezone(UTC)
    return Freshness(now, age, age > max_age)


def assess_evidence(
    evidence_items: tuple[Evidence, ...] | list[Evidence],
    *,
    now: datetime,
    max_age: timedelta,
    limited_at_or_below: float = 0.1,
) -> "Assessment":
    """Resolve evidence deterministically and derive a cautious quota state.

    Source authority, event time, confidence, and identity select one evidence
    record. Freshness is applied after selection and never changes authority.
    A configured limit without current usage/remaining produces ``unknown``.
    """
    _validate_timestamp(now, "now")
    if not 0 <= limited_at_or_below <= 1:
        raise ValueError("limited_at_or_below must be between 0 and 1")
    if not evidence_items:
        raise ValueError("at least one evidence item is required")
    keys = {(item.provider, item.resource, item.scope_id) for item in evidence_items}
    if len(keys) != 1:
        raise ValueError("evidence must describe one provider/resource/scope")
    authority = {
        EvidenceKind.UNKNOWN: 0,
        EvidenceKind.PUBLISHED_POLICY: 1,
        EvidenceKind.ESTIMATED: 2,
        EvidenceKind.OBSERVED: 3,
        EvidenceKind.DASHBOARD_DERIVED: 4,
        EvidenceKind.PROVIDER_REPORTED: 5,
    }
    winner = max(
        evidence_items,
        key=lambda item: (
            authority[item.kind],
            item.observed_at.astimezone(UTC),
            item.confidence,
            item.identity,
        ),
    )
    freshness = evaluate_freshness(winner, now=now, max_age=max_age)
    if freshness.stale:
        state = AssessmentState.STALE
        reason = "highest-ranked evidence exceeded the configured freshness age"
    elif winner.kind == EvidenceKind.PUBLISHED_POLICY:
        state = AssessmentState.UNKNOWN
        reason = "published policy describes configured terms, not live remaining quota"
    else:
        remaining = next(
            (item.value for item in winner.measurements if item.kind == MeasurementKind.REMAINING),
            None,
        )
        limit = next(
            (item.value for item in winner.measurements if item.kind == MeasurementKind.LIMIT),
            None,
        )
        used = next(
            (item.value for item in winner.measurements if item.kind == MeasurementKind.USED),
            None,
        )
        if remaining is None and limit is not None and used is not None:
            remaining = limit - used
        if remaining is not None and limit is not None and remaining > limit:
            state = AssessmentState.UNKNOWN
            reason = "measurements are internally inconsistent"
        elif remaining is None:
            state = AssessmentState.UNKNOWN
            reason = "evidence does not contain enough measurements to assess remaining capacity"
        elif remaining <= 0:
            state = AssessmentState.EXHAUSTED
            reason = "reported or derived remaining capacity is zero or below"
        elif limit is not None and limit > 0 and remaining / limit <= limited_at_or_below:
            state = AssessmentState.LIMITED
            reason = "remaining capacity is at or below the configured threshold"
        else:
            state = AssessmentState.AVAILABLE
            reason = "positive current remaining capacity is supported by evidence"
    return Assessment(
        provider=winner.provider,
        resource=winner.resource,
        scope_id=winner.scope_id,
        state=state,
        evidence_ids=(winner.identity,),
        reason=reason,
        assessed_at=now,
        max_age=max_age,
        limited_at_or_below=limited_at_or_below,
    )


@dataclass(frozen=True, slots=True)
class Assessment:
    """Derived explanation referencing evidence without mutating it."""

    provider: str
    resource: str
    scope_id: str
    state: AssessmentState
    evidence_ids: tuple[str, ...]
    reason: str
    assessed_at: datetime
    max_age: timedelta | None = None
    limited_at_or_below: float | None = None

    def __post_init__(self) -> None:
        _validate_timestamp(self.assessed_at, "assessed_at")
        if not self.provider.strip() or not self.resource.strip() or not self.scope_id.strip():
            raise ValueError("assessment identifiers cannot be empty")
        if not self.reason.strip():
            raise ValueError("assessment reason cannot be empty")
        if self.max_age is not None and self.max_age < timedelta(0):
            raise ValueError("assessment max_age cannot be negative")
        if self.limited_at_or_below is not None and not 0 <= self.limited_at_or_below <= 1:
            raise ValueError("assessment threshold must be between 0 and 1")
        object.__setattr__(self, "provider", self.provider.strip().casefold())
        object.__setattr__(self, "resource", self.resource.strip().casefold())
        object.__setattr__(self, "scope_id", self.scope_id.strip())


def _validate_timestamp(value: datetime, name: str) -> None:
    if value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware with a usable UTC offset")


def _utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds")
