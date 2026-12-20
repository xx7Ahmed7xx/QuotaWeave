"""Storage contract and observation reconciliation outcomes."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from quotaweave.domain.models import QuotaStatus


class SaveDisposition(StrEnum):
    """Whether a saved observation changed the resolved current status."""

    ACCEPTED = "accepted"
    RETAINED = "retained"
    UNCHANGED = "unchanged"


@dataclass(frozen=True, slots=True)
class SaveResult:
    """Explicit result of reconciling an observation with current status."""

    disposition: SaveDisposition
    reason: str


class QuotaStorage(Protocol):
    """Backend contract for resolved quota statuses."""

    def save(self, status: QuotaStatus) -> SaveResult:
        """Reconcile an observation and report why it was accepted or retained."""

    def get(self, provider: str, resource: str) -> QuotaStatus | None:
        """Return the resolved status for a provider/resource pair."""

    def list_all(self) -> list[QuotaStatus]:
        """Return all resolved statuses."""


class ObservationHistoryStorage(QuotaStorage, Protocol):
    """Storage that also retains raw observations and supports resolution rebuilds."""

    def list_observations(self, provider: str, resource: str) -> list[QuotaStatus]:
        """Return immutable observations for a normalized provider/resource pair."""

    def rebuild(self) -> int:
        """Recalculate and replace all resolved statuses; return their count."""
