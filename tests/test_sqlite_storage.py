import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from quotaweave.adapters import OpenAIRateLimitAdapter
from quotaweave.core.engine import QuotaEngine
from quotaweave.domain.evidence import (
    CollectionMethod,
    Evidence,
    EvidenceKind,
    Measurement,
    MeasurementKind,
)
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


def test_read_only_database_path_with_uri_characters(tmp_path):
    database = tmp_path / "quota # history.sqlite3"
    observation = status(used=7)

    with SQLiteStorage(database) as storage:
        storage.save(observation)

    with SQLiteStorage(database, read_only=True) as storage:
        assert storage.get("p", "r") == observation


def test_one_sqlite_connection_supports_serialized_cross_thread_access(tmp_path):
    storage = SQLiteStorage(tmp_path / "shared-connection.db")
    base = datetime(2025, 1, 1, tzinfo=UTC)
    with ThreadPoolExecutor(max_workers=6) as executor:
        results = list(
            executor.map(
                lambda index: storage.save(
                    status(used=index, observed_at=base + timedelta(seconds=index))
                ),
                range(12),
            )
        )

    assert len(results) == 12
    assert len(storage.list_observations("p", "r")) == 12
    assert storage.get("p", "r").used == 11
    storage.close()


def test_scoped_evidence_persistence_duplicate_and_history(tmp_path):
    database = tmp_path / "evidence.db"
    evidence = Evidence(
        provider="OpenAI",
        resource="model:gpt-test",
        scope_id="project:one",
        profile_id="work",
        kind=EvidenceKind.PROVIDER_REPORTED,
        method=CollectionMethod.ACTIVE_API,
        observed_at=datetime(2025, 1, 1, tzinfo=UTC),
        collected_at=datetime(2025, 1, 1, tzinfo=UTC),
        confidence=1,
        measurements=(Measurement("rpm", MeasurementKind.LIMIT, "requests", 60),),
    )
    with SQLiteStorage(database) as storage:
        assert storage.save_evidence(evidence)
        assert not storage.save_evidence(evidence)
        assert storage.list_evidence("openai", "model:gpt-test", "project:one") == [evidence]
        assert storage.list_evidence("openai", "model:gpt-test", "project:two") == []
    with SQLiteStorage(database, read_only=True) as reopened:
        assert reopened.list_evidence("openai", "model:gpt-test", "project:one") == [evidence]


def test_sqlite_evidence_history_orders_different_offsets_chronologically(tmp_path):
    storage = SQLiteStorage(tmp_path / "mixed-offset.db")
    base = dict(
        provider="p", resource="r", scope_id="s", kind=EvidenceKind.OBSERVED,
        method=CollectionMethod.MANUAL, confidence=0.5,
    )
    later_utc = Evidence(
        **base,
        observed_at=datetime.fromisoformat("2025-01-01T08:30:00+00:00"),
        collected_at=datetime.fromisoformat("2025-01-01T08:30:00+00:00"),
    )
    earlier_utc = Evidence(
        **base,
        observed_at=datetime.fromisoformat("2025-01-01T10:00:00+02:00"),
        collected_at=datetime.fromisoformat("2025-01-01T10:00:00+02:00"),
    )
    storage.save_evidence(later_utc)
    storage.save_evidence(earlier_utc)
    assert storage.list_evidence("p", "r", "s") == [earlier_utc, later_utc]
    storage.close()


def test_scope_identifiers_preserve_case_for_distinct_provider_scopes(tmp_path):
    storage = SQLiteStorage(tmp_path / "scope-case.db")
    base = dict(
        provider="p",
        resource="r",
        kind=EvidenceKind.PROVIDER_REPORTED,
        method=CollectionMethod.ACTIVE_API,
        observed_at=datetime(2025, 1, 1, tzinfo=UTC),
        collected_at=datetime(2025, 1, 1, tzinfo=UTC),
        confidence=1,
    )
    upper = Evidence(**base, scope_id="project:ABC")
    lower = Evidence(**base, scope_id="project:abc")

    assert upper.identity != lower.identity
    assert storage.save_evidence(upper)
    assert storage.save_evidence(lower)
    assert storage.list_evidence("P", "R", "project:ABC") == [upper]
    assert storage.list_evidence("p", "r", "project:abc") == [lower]
    storage.close()


def test_evidence_conflicts_and_multiple_scopes_are_retained(tmp_path):
    storage = SQLiteStorage(tmp_path / "evidence.db")
    base = dict(
        provider="p",
        resource="r",
        kind=EvidenceKind.PROVIDER_REPORTED,
        method=CollectionMethod.ACTIVE_API,
        observed_at=datetime(2025, 1, 1, tzinfo=UTC),
        collected_at=datetime(2025, 1, 1, tzinfo=UTC),
        confidence=1,
    )
    first = Evidence(**base, scope_id="account:a", measurements=(
        Measurement("rpm", MeasurementKind.LIMIT, "requests", 10),
    ))
    conflict = Evidence(**base, scope_id="account:a", measurements=(
        Measurement("rpm", MeasurementKind.LIMIT, "requests", 20),
    ))
    other_scope = Evidence(**base, scope_id="account:b", measurements=(
        Measurement("rpm", MeasurementKind.LIMIT, "requests", 30),
    ))
    assert all(storage.save_evidence(item) for item in (first, conflict, other_scope))
    assert len(storage.list_evidence("p", "r", "account:a")) == 2
    assert len(storage.list_evidence("p", "r", "account:b")) == 1
    storage.close()


def test_schema_v1_migrates_without_changing_legacy_history(tmp_path):
    """Synthetic database matching documented v1 layout; not a real install capture."""
    database = tmp_path / "schema-v1.db"
    value = status(
        used=7,
        observed_at=datetime(2025, 1, 2, tzinfo=UTC),
        source=ObservationSource.PROVIDER_REPORTED,
        confidence=1,
    )
    older = status(
        used=2,
        observed_at=datetime(2025, 1, 1, tzinfo=UTC),
        source=ObservationSource.ESTIMATED,
        confidence=0.8,
    )
    observation_id = "legacy-stable-id"
    with sqlite3.connect(database) as connection:
        connection.executescript(
            """CREATE TABLE schema_info(singleton INTEGER PRIMARY KEY, version INTEGER NOT NULL);
               INSERT INTO schema_info VALUES (1, 1);
               CREATE TABLE observations (
                 observation_id TEXT PRIMARY KEY, provider TEXT NOT NULL, resource TEXT NOT NULL,
                     quota_limit INTEGER NOT NULL CHECK (quota_limit >= 0),
                     used INTEGER NOT NULL CHECK (used >= 0), unit TEXT NOT NULL,
                     observed_at TEXT NOT NULL, source TEXT NOT NULL,
                     confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
                 reset_at TEXT);
                   CREATE INDEX observations_lookup_idx
                     ON observations(provider, resource, observed_at);
               CREATE TABLE resolved_statuses (
                 provider TEXT NOT NULL, resource TEXT NOT NULL,
                 winning_observation_id TEXT NOT NULL REFERENCES observations(observation_id),
                 resolution_reason TEXT NOT NULL, PRIMARY KEY(provider, resource));
                   CREATE TRIGGER observations_no_update BEFORE UPDATE ON observations
                     BEGIN SELECT RAISE(ABORT, 'observations are immutable'); END;
                   CREATE TRIGGER observations_no_delete BEFORE DELETE ON observations
                     BEGIN SELECT RAISE(ABORT, 'observations are immutable'); END;
            """
        )
        for current_id, current in ((observation_id, value), ("legacy-older-id", older)):
            connection.execute(
                "INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (current_id, current.provider, current.resource, current.limit, current.used,
                 current.unit, current.observed_at.isoformat(timespec="microseconds"),
                 current.source.value, current.confidence, None),
            )
        connection.execute(
            "INSERT INTO resolved_statuses VALUES (?, ?, ?, ?)",
            (value.provider, value.resource, observation_id, "fixture winner"),
        )
        pre_migration_observations = connection.execute(
            "SELECT observation_id, provider, resource, quota_limit, used, unit, observed_at, "
            "source, confidence, reset_at FROM observations ORDER BY observation_id"
        ).fetchall()
        pre_migration_winners = connection.execute(
            "SELECT provider, resource, winning_observation_id, resolution_reason "
            "FROM resolved_statuses"
        ).fetchall()
    with SQLiteStorage(database, read_only=True) as old_version:
        legacy_view = old_version.list_evidence("p", "r", "legacy-unscoped")
        assert len(legacy_view) == 2
        assert any(item.measurements[1].value == 7 for item in legacy_view)
    with SQLiteStorage(database) as migrated:
        assert migrated.get("p", "r").used == 7
        migrated_ids = {
            row[0]
            for row in migrated._connection.execute(
                "SELECT observation_id FROM observations"
            ).fetchall()
        }
        assert migrated_ids == {observation_id, "legacy-older-id"}
        post_migration_observations = [
            tuple(row) for row in migrated._connection.execute(
                "SELECT observation_id, provider, resource, quota_limit, used, unit, observed_at, "
                "source, confidence, reset_at FROM observations ORDER BY observation_id"
            ).fetchall()
        ]
        post_migration_winners = [
            tuple(row) for row in migrated._connection.execute(
                "SELECT provider, resource, winning_observation_id, resolution_reason "
                "FROM resolved_statuses"
            ).fetchall()
        ]
        assert post_migration_observations == pre_migration_observations
        assert post_migration_winners == pre_migration_winners
        assert len(migrated.list_observations("p", "r")) == len(pre_migration_observations)
        assert migrated._connection.execute(
            "SELECT version FROM schema_info"
        ).fetchone()[0] == 2
        legacy = migrated.list_evidence("p", "r", "legacy-unscoped")
        assert len(legacy) == 2
        assert all(item.method == CollectionMethod.LEGACY_UNKNOWN for item in legacy)
        assert all(item.measurements[0].kind == MeasurementKind.LIMIT for item in legacy)
        assert all(not migrated.save_evidence(item) for item in legacy)


def test_schema_v1_migration_failure_rolls_back_to_v1(tmp_path):
    database = tmp_path / "broken-v1.db"
    with sqlite3.connect(database) as connection:
        connection.executescript(
            """CREATE TABLE schema_info(singleton INTEGER PRIMARY KEY, version INTEGER NOT NULL);
               INSERT INTO schema_info VALUES (1, 1);
               CREATE TABLE observations (
                 observation_id TEXT PRIMARY KEY, provider TEXT NOT NULL, resource TEXT NOT NULL,
                 quota_limit INTEGER NOT NULL, used INTEGER NOT NULL, unit TEXT NOT NULL,
                 observed_at TEXT NOT NULL, source TEXT NOT NULL, confidence REAL NOT NULL,
                 reset_at TEXT);
               CREATE TABLE resolved_statuses (
                 provider TEXT NOT NULL, resource TEXT NOT NULL,
                 winning_observation_id TEXT NOT NULL, resolution_reason TEXT NOT NULL,
                 PRIMARY KEY(provider, resource));
               INSERT INTO observations VALUES
                 ('bad', 'p', 'r', 10, 2, 'requests', '2025-01-01T00:00:00+00:00',
                  'invalid-source', 0.5, NULL);
            """
        )
    with pytest.raises(ValueError, match="invalid-source"):
        SQLiteStorage(database)
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT version FROM schema_info").fetchone()[0] == 1
        assert connection.execute(
            "SELECT count(*) FROM sqlite_master WHERE name = 'evidence_records'"
        ).fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM observations").fetchone()[0] == 1


def test_evidence_history_is_immutable(tmp_path):
    storage = SQLiteStorage(tmp_path / "evidence.db")
    evidence = Evidence(
        provider="p", resource="r", scope_id="s", kind=EvidenceKind.OBSERVED,
        method=CollectionMethod.MANUAL, observed_at=datetime(2025, 1, 1, tzinfo=UTC),
        collected_at=datetime(2025, 1, 1, tzinfo=UTC), confidence=0.5,
    )
    storage.save_evidence(evidence)
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        storage._connection.execute("DELETE FROM evidence_records")
    storage.close()


def test_evidence_transaction_rolls_back_if_measurement_insert_fails(tmp_path):
    storage = SQLiteStorage(tmp_path / "evidence-rollback.db")
    storage._connection.execute(
        """CREATE TRIGGER fail_measurement BEFORE INSERT ON measurements
           BEGIN SELECT RAISE(ABORT, 'forced evidence failure'); END"""
    )
    evidence = Evidence(
        provider="p", resource="r", scope_id="s", kind=EvidenceKind.OBSERVED,
        method=CollectionMethod.MANUAL, observed_at=datetime(2025, 1, 1, tzinfo=UTC),
        collected_at=datetime(2025, 1, 1, tzinfo=UTC), confidence=0.5,
        measurements=(Measurement("used", MeasurementKind.USED, "tokens", 3),),
    )
    with pytest.raises(sqlite3.IntegrityError, match="forced evidence failure"):
        storage.save_evidence(evidence)
    assert storage.list_evidence("p", "r", "s") == []
    storage.close()


def assessment_evidence(scope_id="project:a", used=95, observed_at=None):
    return Evidence(
        provider="p",
        resource="r",
        scope_id=scope_id,
        kind=EvidenceKind.PROVIDER_REPORTED,
        method=CollectionMethod.RESPONSE_HEADER,
        observed_at=observed_at or datetime(2025, 1, 1, tzinfo=UTC),
        collected_at=observed_at or datetime(2025, 1, 1, tzinfo=UTC),
        confidence=1,
        measurements=(
            Measurement("limit", MeasurementKind.LIMIT, "requests", 100),
            Measurement("used", MeasurementKind.USED, "requests", used),
        ),
    )


def test_scoped_assessment_persists_rebuilds_and_invalidates_after_new_evidence(tmp_path):
    database = tmp_path / "assessment.db"
    with SQLiteStorage(database) as storage:
        storage.save_evidence(assessment_evidence())
        storage.save_evidence(assessment_evidence("project:b", used=10))
        assert storage.get_assessment("p", "r", "project:a") is None
        assert storage.rebuild_assessments(
            now=datetime(2025, 1, 1, tzinfo=UTC), max_age=timedelta(minutes=5)
        ) == 2
        assessment = storage.get_assessment("p", "r", "project:a")
        assert assessment.state.value == "limited"
        assert assessment.max_age == timedelta(minutes=5)
        assert assessment.limited_at_or_below == 0.1
        assert len(storage.list_assessments()) == 2
    with SQLiteStorage(database) as reopened:
        assert reopened.get_assessment("p", "r", "project:b").state.value == "available"
        reopened.save_evidence(
            assessment_evidence(
                "project:a", used=100, observed_at=datetime(2025, 1, 2, tzinfo=UTC)
            )
        )
        assert reopened.get_assessment("p", "r", "project:a") is None


def test_assessment_rebuild_failure_rolls_back_projection_changes(tmp_path):
    storage = SQLiteStorage(tmp_path / "assessment-rollback.db")
    storage.save_evidence(assessment_evidence())
    storage.rebuild_assessments(
        now=datetime(2025, 1, 1, tzinfo=UTC), max_age=timedelta(minutes=5)
    )
    previous = storage.get_assessment("p", "r", "project:a")
    storage._connection.execute(
        """CREATE TRIGGER fail_assessment BEFORE INSERT ON assessments
           BEGIN SELECT RAISE(ABORT, 'forced assessment failure'); END"""
    )
    with pytest.raises(sqlite3.IntegrityError, match="forced assessment failure"):
        storage.rebuild_assessments(
            now=datetime(2025, 1, 2, tzinfo=UTC), max_age=timedelta(minutes=5)
        )
    assert storage.get_assessment("p", "r", "project:a") == previous
    storage.close()
