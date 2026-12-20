"""In-memory quota storage."""

from datetime import datetime

from quotaweave.domain.models import ObservationSource, QuotaStatus
from quotaweave.storage.contract import SaveDisposition, SaveResult

_AUTHORITY = {
    ObservationSource.UNKNOWN: 0,
    ObservationSource.ESTIMATED: 1,
    ObservationSource.OBSERVED: 2,
    ObservationSource.PROVIDER_REPORTED: 3,
}


def observation_rank(status: QuotaStatus) -> tuple[int, datetime, float, tuple[str, ...]]:
    """Return the stable reconciliation rank; higher-ranked evidence wins."""
    tie_break = (
        status.unit,
        str(status.limit),
        str(status.used),
        status.reset_at.isoformat() if status.reset_at else "",
    )
    return (_AUTHORITY[status.source], status.observed_at, status.confidence, tie_break)


def reconcile(
    current: QuotaStatus | None, incoming: QuotaStatus
) -> tuple[QuotaStatus, SaveResult]:
    """Resolve one incoming observation using the Phase 2A policy."""
    if current is None:
        return incoming, SaveResult(SaveDisposition.ACCEPTED, "no current status existed")

    incoming_rank = observation_rank(incoming)
    current_rank = observation_rank(current)
    if incoming_rank > current_rank:
        if _AUTHORITY[incoming.source] > _AUTHORITY[current.source]:
            reason = "higher-authority source replaced current status"
        elif incoming.observed_at > current.observed_at:
            reason = "newer observation of equal authority replaced current status"
        elif incoming.confidence > current.confidence:
            reason = (
                "higher-confidence observation at equal authority and time "
                "replaced current status"
            )
        else:
            reason = "deterministic tie-break selected incoming status"
        return incoming, SaveResult(SaveDisposition.ACCEPTED, reason)

    if incoming_rank == current_rank:
        return current, SaveResult(
            SaveDisposition.UNCHANGED, "observations have equal reconciliation rank"
        )

    if _AUTHORITY[incoming.source] < _AUTHORITY[current.source]:
        reason = "lower-authority source retained; current status preserved"
    elif incoming.observed_at < current.observed_at:
        reason = "older observation of equal authority retained; current status preserved"
    elif incoming.confidence < current.confidence:
        reason = "lower-confidence observation at equal authority and time retained"
    else:
        reason = "deterministic tie-break retained current status"
    return current, SaveResult(SaveDisposition.RETAINED, reason)


class InMemoryStorage:
    """Simple storage implementation for local and test deployments."""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str], QuotaStatus] = {}

    def save(self, status: QuotaStatus) -> SaveResult:
        key = (status.provider, status.resource)
        resolved, result = reconcile(self._items.get(key), status)
        self._items[key] = resolved
        return result

    def get(self, provider: str, resource: str) -> QuotaStatus | None:
        key = (provider.strip().casefold(), resource.strip().casefold())
        return self._items.get(key)

    def list_all(self) -> list[QuotaStatus]:
        return list(self._items.values())

    def clear(self) -> None:
        self._items.clear()
