"""QuotaWeave core state engine."""

from quotaweave.domain.models import QuotaStatus
from quotaweave.storage.contract import QuotaStorage, SaveResult
from quotaweave.storage.memory import InMemoryStorage


class QuotaEngine:
    """Provider-independent quota state manager."""

    def __init__(self, storage: QuotaStorage | None = None) -> None:
        self.storage = storage if storage is not None else InMemoryStorage()

    def record(self, status: QuotaStatus) -> SaveResult:
        """Record an observation and return its reconciliation outcome."""
        return self.storage.save(status)

    def get_status(
        self,
        provider: str,
        resource: str,
    ) -> QuotaStatus | None:
        return self.storage.get(provider, resource)

    def list_statuses(self) -> list[QuotaStatus]:
        return self.storage.list_all()
