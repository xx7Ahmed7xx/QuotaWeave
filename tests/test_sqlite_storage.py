import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest

from quotaweave.adapters import OpenAIRateLimitAdapter
from quotaweave.core.engine import QuotaEngine
from quotaweave.domain.models import ObservationSource, QuotaStatus
from quotaweave.storage.contract import SaveDisposition
from quotaweave.storage.memory import InMemoryStorage
from quotaweave.storage.sqlite import SCHEMA_VERSION, SQLiteStorage


def status(
    provider="p",
    resource="r",
    *,
    used=1,
    limit=10,
    observed_at=None,
    source=ObservationSource.OBSERVED,
    confidence=0.5,
):
    return QuotaStatus(
        provider=provider,
        resource=resource,
        limit=limit,
        used=used,
        unit="requests",
        observed_at=observed_at or datetime(2025, 1, 1, tzinfo=UTC),
        source=source,
        confidence=confidence,
        reset_at=datetime(2025, 1, 2, tzinfo=UTC),
    )


def test_sqlite_save_and_retrieve(tmp_path):
    storage = SQLiteStorage(tmp_path / "quota.db")
    value = status()
    assert storage.save(value).disposition == SaveDisposition.ACCEPTED
    assert storage.get("P", "R") == value
    storage.close()


def test_multiple_provider_resource_pairs(tmp_path):
    storage = SQLiteStorage(tmp_path / "quota.db")
    engine = QuotaEngine(storage)
    engine.record(status("p1", "r1"))
    engine.record(status("p1", "r2"))
    engine.record(status("p2", "r1"))
    assert len(engine.list_statuses()) == 3
    storage.close()


def test_older_observation_is_retained_in_history(tmp_path):
    storage = SQLiteStorage(tmp_path / "quota.db")
    newer = status(used=2, observed_at=datetime(2025, 1, 2, tzinfo=UTC))
    older = status(used=1)
    storage.save(newer)
    result = storage.save(older)
    assert result.disposition == SaveDisposition.RETAINED
    assert storage.get("p", "r") == newer
    assert len(storage.list_observations("p", "r")) == 2
    storage.close()


def test_higher_authority_wins_and_conflict_is_retained(tmp_path):
    storage = SQLiteStorage(tmp_path / "quota.db")
    estimate = status(used=8, source=ObservationSource.ESTIMATED, confidence=1)
    reported = status(used=3, source=ObservationSource.PROVIDER_REPORTED, confidence=0.3)
    storage.save(estimate)
    result = storage.save(reported)
    assert result.disposition == SaveDisposition.ACCEPTED
    assert storage.get("p", "r") == reported
    assert len(storage.list_observations("p", "r")) == 2
    assert "higher-authority" in storage.get_resolution_reason("p", "r")
    storage.close()


def test_duplicate_submission_is_idempotent(tmp_path):
    storage = SQLiteStorage(tmp_path / "quota.db")
    value = status()
    storage.save(value)
    result = storage.save(value)
    assert result.disposition == SaveDisposition.UNCHANGED
    assert len(storage.list_observations("p", "r")) == 1
    storage.close()


def test_equal_timestamp_conflict_uses_confidence(tmp_path):
    storage = SQLiteStorage(tmp_path / "quota.db")
    storage.save(status(used=2, confidence=0.4))
    winner = status(used=3, confidence=0.8)
    result = storage.save(winner)
    assert result.disposition == SaveDisposition.ACCEPTED
    assert storage.get("p", "r") == winner
    storage.close()


def test_over_limit_usage_round_trips(tmp_path):
    storage = SQLiteStorage(tmp_path / "quota.db")
    value = status(used=13, limit=10)
    storage.save(value)
    loaded = storage.get("p", "r")
    assert loaded == value
    assert loaded.overage == 3
    assert loaded.remaining == 0
    storage.close()


def test_close_and_reopen_recovers_status_and_history(tmp_path):
    database = tmp_path / "quota.db"
    original = status(used=4)
    with SQLiteStorage(database) as storage:
        storage.save(original)
        storage.save(status(used=6, observed_at=datetime(2025, 1, 2, tzinfo=UTC)))
    reopened = SQLiteStorage(database)
    assert reopened.get("p", "r").used == 6
    assert len(reopened.list_observations("p", "r")) == 2
    reopened.close()


def test_schema_version_is_written_and_future_version_rejected(tmp_path):
    database = tmp_path / "quota.db"
    storage = SQLiteStorage(database)
    assert storage._connection.execute(
        "SELECT version FROM schema_info WHERE singleton = 1"
    ).fetchone()[0] == SCHEMA_VERSION
    storage.close()
    import sqlite3

    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE schema_info SET version = ? WHERE singleton = 1", (999,))
    with pytest.raises(RuntimeError, match="newer than supported"):
        SQLiteStorage(database)


def test_failed_resolution_rolls_back_history_insert(tmp_path):
    storage = SQLiteStorage(tmp_path / "quota.db")
    storage._connection.execute(
        """CREATE TRIGGER fail_resolution BEFORE INSERT ON resolved_statuses
           BEGIN SELECT RAISE(ABORT, 'forced failure'); END"""
    )
    with pytest.raises(Exception, match="forced failure"):
        storage.save(status())
    assert storage.list_observations("p", "r") == []
    assert storage.get("p", "r") is None
    storage.close()


def test_rebuild_restores_resolved_status_from_history(tmp_path):
    storage = SQLiteStorage(tmp_path / "quota.db")
    older = status(used=2)
    newer = status(used=7, observed_at=datetime(2025, 1, 2, tzinfo=UTC))
    storage.save(older)
    storage.save(newer)
    storage._connection.execute("DELETE FROM resolved_statuses")
    assert storage.rebuild() == 1
    assert storage.get("p", "r") == newer
    assert len(storage.list_observations("p", "r")) == 2
    storage.close()


def test_sqlite_and_memory_reconcile_consistently(tmp_path):
    memory = InMemoryStorage()
    sqlite = SQLiteStorage(tmp_path / "quota.db")
    incoming = [
        status(used=8, source=ObservationSource.ESTIMATED, confidence=1),
        status(used=4, source=ObservationSource.PROVIDER_REPORTED, confidence=0.4),
        status(used=2, source=ObservationSource.PROVIDER_REPORTED, confidence=0.9),
    ]
    memory_results = [memory.save(item) for item in incoming]
    sqlite_results = [sqlite.save(item) for item in incoming]
    assert [result.disposition for result in sqlite_results] == [
        result.disposition for result in memory_results
    ]
    assert sqlite.get("p", "r") == memory.get("p", "r")
    sqlite.close()


def test_memory_database_supports_lifecycle():
    storage = SQLiteStorage(":memory:")
    storage.save(status())
    assert storage.get("p", "r") == status()
    storage.close()


def test_openai_adapter_observations_persist_and_reopen(tmp_path):
    database = tmp_path / "adapter.db"
    adapted = OpenAIRateLimitAdapter().observe(
        {
            "x-ratelimit-limit-requests": "60",
            "x-ratelimit-remaining-requests": "47",
            "x-ratelimit-limit-tokens": "150000",
            "x-ratelimit-remaining-tokens": "149984",
        },
        datetime(2025, 1, 1, tzinfo=UTC),
    )
    with SQLiteStorage(database) as storage:
        engine = QuotaEngine(storage)
        for observation in adapted.observations:
            engine.record(observation)
        assert len(engine.list_statuses()) == 2
        assert len(storage.list_observations("openai", "requests_per_window")) == 1

    reopened = SQLiteStorage(database)
    assert reopened.get("openai", "tokens_per_window").used == 16
    reopened.close()


def test_observation_history_rejects_updates_and_deletes(tmp_path):
    storage = SQLiteStorage(tmp_path / "quota.db")
    storage.save(status())
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        storage._connection.execute("UPDATE observations SET used = 2")
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        storage._connection.execute("DELETE FROM observations")
    assert len(storage.list_observations("p", "r")) == 1
    storage.close()


def test_concurrent_connections_preserve_all_observations_and_latest_status(tmp_path):
    database = tmp_path / "concurrent.db"
    timestamps = [datetime(2025, 1, 1, tzinfo=UTC).replace(second=index) for index in range(12)]
    observations = [
        status(used=index + 1, observed_at=timestamp)
        for index, timestamp in enumerate(timestamps)
    ]

    def save_one(observation):
        with SQLiteStorage(database) as storage:
            return storage.save(observation)

    with ThreadPoolExecutor(max_workers=6) as executor:
        results = list(executor.map(save_one, observations))

    assert len(results) == len(observations)
    with SQLiteStorage(database, read_only=True) as storage:
        assert len(storage.list_observations("p", "r")) == 12
        assert storage.get("p", "r") == observations[-1]
