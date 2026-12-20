"""QuotaWeave core state engine."""

from quotaweave.domain.models import QuotaStatus
from quotaweave.storage.memory import InMemoryStorage


class QuotaEngine:
    """Provider-independent quota state manager."""

    def __init__(self, storage: InMemoryStorage | None = None) -> None:
        self.storage = storage or InMemoryStorage()

    def record(self, status: QuotaStatus) -> None:
        self.storage.save(status)

    def get_status(
        self,
        provider: str,
        resource: str,
    ) -> QuotaStatus | None:
        return self.storage.get(provider, resource)

    def list_statuses(self) -> list[QuotaStatus]:
        return self.storage.list_all()