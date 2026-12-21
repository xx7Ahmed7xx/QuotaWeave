"""In-memory quota storage."""

from datetime import datetime, timedelta

from quotaweave.domain.evidence import Assessment, Evidence, assess_evidence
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
        self._evidence: dict[str, Evidence] = {}
        self._assessments: dict[tuple[str, str, str], Assessment] = {}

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
        self._evidence.clear()
        self._assessments.clear()

    def save_evidence(self, evidence: Evidence) -> bool:
        """Retain rich evidence idempotently in memory."""
        if evidence.identity in self._evidence:
            return False
        self._evidence[evidence.identity] = evidence
        self._assessments.pop((evidence.provider, evidence.resource, evidence.scope_id), None)
        return True

    def list_evidence(self, provider: str, resource: str, scope_id: str) -> list[Evidence]:
        """List evidence for one explicit normalized scope."""
        key = (
            provider.strip().casefold(),
            resource.strip().casefold(),
            scope_id.strip(),
        )
        return sorted(
            (
                item
                for item in self._evidence.values()
                if (item.provider, item.resource, item.scope_id) == key
            ),
            key=lambda item: (item.collected_at, item.identity),
        )

    def rebuild_assessments(
        self,
        *,
        now: datetime,
        max_age: timedelta,
        limited_at_or_below: float = 0.1,
    ) -> int:
        """Rebuild all scoped assessments from retained evidence."""
        groups = {
            (item.provider, item.resource, item.scope_id) for item in self._evidence.values()
        }
        rebuilt = {
            key: assess_evidence(
                self.list_evidence(*key),
                now=now,
                max_age=max_age,
                limited_at_or_below=limited_at_or_below,
            )
            for key in groups
        }
        self._assessments = rebuilt
        return len(rebuilt)

    def get_assessment(self, provider: str, resource: str, scope_id: str) -> Assessment | None:
        """Return the rebuilt scoped assessment, if current."""
        key = (
            provider.strip().casefold(),
            resource.strip().casefold(),
            scope_id.strip(),
        )
        return self._assessments.get(key)

    def list_assessments(self) -> list[Assessment]:
        """List rebuilt assessments in deterministic order."""
        return [self._assessments[key] for key in sorted(self._assessments)]
