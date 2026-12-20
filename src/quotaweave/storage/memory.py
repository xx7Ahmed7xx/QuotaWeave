"""In-memory quota storage."""

from quotaweave.domain.models import QuotaStatus


class InMemoryStorage:
    """Simple storage implementation for local and test deployments."""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str], QuotaStatus] = {}

    def save(self, status: QuotaStatus) -> None:
        key = (status.provider.lower(), status.resource.lower())
        self._items[key] = status

    def get(self, provider: str, resource: str) -> QuotaStatus | None:
        key = (provider.lower(), resource.lower())
        return self._items.get(key)

    def list_all(self) -> list[QuotaStatus]:
        return list(self._items.values())

    def clear(self) -> None:
        self._items.clear()