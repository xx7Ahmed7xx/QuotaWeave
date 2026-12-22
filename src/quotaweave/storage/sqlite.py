"""SQLite persistence with immutable observation history and resolved statuses."""

import hashlib
import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import wraps
from pathlib import Path
from threading import RLock
from typing import Any, TypeVar

from quotaweave.domain.evidence import (
    Assessment,
    AssessmentState,
    CollectionMethod,
    Evidence,
    EvidenceKind,
    Measurement,
    MeasurementKind,
    assess_evidence,
)
from quotaweave.domain.models import ObservationSource, QuotaStatus
from quotaweave.storage.contract import SaveDisposition, SaveResult
from quotaweave.storage.memory import reconcile

SCHEMA_VERSION = 2
_R = TypeVar("_R")


def _serialized(method: Callable[..., _R]) -> Callable[..., _R]:
    """Serialize access to one SQLite connection across application threads."""
    @wraps(method)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> _R:
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper


def _timestamp(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat(timespec="microseconds")


def _identity_timestamp(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _observation_id(status: QuotaStatus) -> str:
    """Hash canonical observation content; equivalent timezone offsets share identity."""
    payload = [
        status.provider,
        status.resource,
        status.limit,
        status.used,
        status.unit,
        _identity_timestamp(status.observed_at),
        status.source.value,
        status.confidence,
        _identity_timestamp(status.reset_at),
    ]
    canonical = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _from_row(row: sqlite3.Row) -> QuotaStatus:
    return QuotaStatus(
        provider=row["provider"],
        resource=row["resource"],
        limit=row["quota_limit"],
        used=row["used"],
        unit=row["unit"],
        observed_at=datetime.fromisoformat(row["observed_at"]),
        source=ObservationSource(row["source"]),
        confidence=row["confidence"],
        reset_at=datetime.fromisoformat(row["reset_at"]) if row["reset_at"] else None,
    )


class SQLiteStorage:
    """Persistent observation history and resolved status storage.

    The supplied path may be a filesystem path or ``":memory:"``. Call
    :meth:`close` when finished; the connection is not opened implicitly again.
    """

    def __init__(self, database: str | Path, *, read_only: bool = False) -> None:
        self.database = str(database)
        self.read_only = read_only
        self._lock = RLock()
        if read_only:
            if self.database == ":memory:":
                raise ValueError("read-only mode requires an existing file database")
            database_uri = f"{Path(self.database).resolve().as_uri()}?mode=ro"
            self._connection = sqlite3.connect(
                database_uri, uri=True, isolation_level=None, check_same_thread=False
            )
        else:
            self._connection = sqlite3.connect(
                self.database, isolation_level=None, check_same_thread=False
            )
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        try:
            if read_only:
                self._validate_existing_schema()
            else:
                self._initialize_schema()
        except Exception:
            self._connection.close()
            raise

    def _validate_existing_schema(self) -> None:
        row = self._connection.execute(
            "SELECT version FROM schema_info WHERE singleton = 1"
        ).fetchone()
        if row is None or row["version"] not in (1, SCHEMA_VERSION):
            version = row["version"] if row else "missing"
            raise RuntimeError(
                f"read-only database schema version {version} is not supported "
                f"(supported versions are 1 through {SCHEMA_VERSION})"
            )

    def _initialize_schema(self) -> None:
        connection = self._connection
        connection.execute("BEGIN IMMEDIATE")
        try:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS schema_info "
                "(singleton INTEGER PRIMARY KEY CHECK (singleton = 1), version INTEGER NOT NULL)"
            )
            row = connection.execute(
                "SELECT version FROM schema_info WHERE singleton = 1"
            ).fetchone()
            version = row["version"] if row else 0
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"database schema version {version} is newer than supported {SCHEMA_VERSION}"
                )
            if version == 0:
                self._migrate_0_to_1()
                version = 1
            if version == 1:
                self._migrate_1_to_2()
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise

    def _migrate_0_to_1(self) -> None:
        connection = self._connection
        connection.execute(
            """CREATE TABLE observations (
                observation_id TEXT PRIMARY KEY,
                provider TEXT NOT NULL,
                resource TEXT NOT NULL,
                quota_limit INTEGER NOT NULL CHECK (quota_limit >= 0),
                used INTEGER NOT NULL CHECK (used >= 0),
                unit TEXT NOT NULL,
                observed_at TEXT NOT NULL,
                source TEXT NOT NULL,
                confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
                reset_at TEXT
            )"""
        )
        connection.execute(
            "CREATE INDEX observations_lookup_idx "
            "ON observations(provider, resource, observed_at)"
        )
        connection.execute(
            """CREATE TABLE resolved_statuses (
                provider TEXT NOT NULL,
                resource TEXT NOT NULL,
                winning_observation_id TEXT NOT NULL REFERENCES observations(observation_id),
                resolution_reason TEXT NOT NULL,
                PRIMARY KEY (provider, resource)
            )"""
        )
        connection.execute(
            "CREATE TRIGGER observations_no_update BEFORE UPDATE ON observations "
            "BEGIN SELECT RAISE(ABORT, 'observations are immutable'); END"
        )
        connection.execute(
            "CREATE TRIGGER observations_no_delete BEFORE DELETE ON observations "
            "BEGIN SELECT RAISE(ABORT, 'observations are immutable'); END"
        )
        connection.execute(
            "INSERT INTO schema_info(singleton, version) VALUES (1, 1)"
        )

    def _migrate_1_to_2(self) -> None:
        """Add immutable scoped evidence without rewriting schema-v1 history."""
        connection = self._connection
        connection.execute(
            """CREATE TABLE evidence_records (
                evidence_id TEXT PRIMARY KEY,
                provider TEXT NOT NULL,
                resource TEXT NOT NULL,
                scope_id TEXT NOT NULL,
                profile_id TEXT,
                kind TEXT NOT NULL,
                method TEXT NOT NULL,
                observed_at TEXT NOT NULL,
                collected_at TEXT NOT NULL,
                confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
                provenance TEXT,
                payload TEXT NOT NULL
            )"""
        )
        connection.execute(
            "CREATE INDEX evidence_lookup_idx "
            "ON evidence_records(provider, resource, scope_id, collected_at)"
        )
        connection.execute(
            """CREATE TABLE measurements (
                evidence_id TEXT NOT NULL REFERENCES evidence_records(evidence_id),
                name TEXT NOT NULL,
                kind TEXT NOT NULL,
                unit TEXT NOT NULL,
                value TEXT,
                window_seconds INTEGER,
                reset_at TEXT,
                PRIMARY KEY (evidence_id, name)
            )"""
        )
        connection.execute(
            "CREATE INDEX measurement_lookup_idx ON measurements(kind, name, unit)"
        )
        connection.execute(
            """CREATE TABLE assessments (
                provider TEXT NOT NULL,
                resource TEXT NOT NULL,
                scope_id TEXT NOT NULL,
                state TEXT NOT NULL,
                evidence_ids TEXT NOT NULL,
                reason TEXT NOT NULL,
                assessed_at TEXT NOT NULL,
                max_age_seconds REAL NOT NULL,
                limited_at_or_below REAL NOT NULL,
                PRIMARY KEY (provider, resource, scope_id)
            )"""
        )
        connection.execute(
            "CREATE INDEX assessment_state_idx ON assessments(state, assessed_at)"
        )
        connection.execute(
            "CREATE TRIGGER evidence_no_update BEFORE UPDATE ON evidence_records "
            "BEGIN SELECT RAISE(ABORT, 'evidence is immutable'); END"
        )
        connection.execute(
            "CREATE TRIGGER evidence_no_delete BEFORE DELETE ON evidence_records "
            "BEGIN SELECT RAISE(ABORT, 'evidence is immutable'); END"
        )
        connection.execute(
            "CREATE TRIGGER measurements_no_update BEFORE UPDATE ON measurements "
            "BEGIN SELECT RAISE(ABORT, 'measurements are immutable'); END"
        )
        connection.execute(
            "CREATE TRIGGER measurements_no_delete BEFORE DELETE ON measurements "
            "BEGIN SELECT RAISE(ABORT, 'measurements are immutable'); END"
        )
        rows = connection.execute("SELECT * FROM observations ORDER BY observation_id").fetchall()
        for row in rows:
            status = _from_row(row)
            kind = {
                ObservationSource.PROVIDER_REPORTED: EvidenceKind.PROVIDER_REPORTED,
                ObservationSource.OBSERVED: EvidenceKind.OBSERVED,
                ObservationSource.ESTIMATED: EvidenceKind.ESTIMATED,
                ObservationSource.UNKNOWN: EvidenceKind.UNKNOWN,
            }[status.source]
            evidence = Evidence(
                provider=status.provider,
                resource=status.resource,
                scope_id="legacy-unscoped",
                kind=kind,
                method=CollectionMethod.LEGACY_UNKNOWN,
                observed_at=status.observed_at,
                collected_at=status.observed_at,
                confidence=status.confidence,
                measurements=(
                    Measurement(
                        "limit", MeasurementKind.LIMIT, status.unit, status.limit,
                        reset_at=status.reset_at,
                    ),
                    Measurement(
                        "used", MeasurementKind.USED, status.unit, status.used,
                        reset_at=status.reset_at,
                    ),
                ),
            )
            self._insert_evidence(evidence)
        backfilled = connection.execute(
            "SELECT count(*) FROM evidence_records WHERE scope_id = 'legacy-unscoped'"
        ).fetchone()[0]
        if backfilled != len(rows):
            raise RuntimeError("schema-v1 evidence backfill count validation failed")
        connection.execute("UPDATE schema_info SET version = 2 WHERE singleton = 1")

    def _insert_evidence(self, evidence: Evidence, *, evidence_id: str | None = None) -> bool:
        identifier = evidence_id or evidence.identity
        payload = json.dumps(
            {
                "provider": evidence.provider,
                "resource": evidence.resource,
                "scope_id": evidence.scope_id,
                "profile_id": evidence.profile_id,
                "kind": evidence.kind.value,
                "method": evidence.method.value,
                "observed_at": _timestamp(evidence.observed_at),
                "collected_at": _timestamp(evidence.collected_at),
                "confidence": evidence.confidence,
                "provenance": evidence.provenance,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        inserted = self._connection.execute(
            """INSERT OR IGNORE INTO evidence_records
               (evidence_id, provider, resource, scope_id, profile_id, kind, method,
                observed_at, collected_at, confidence, provenance, payload)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                identifier, evidence.provider, evidence.resource, evidence.scope_id,
                evidence.profile_id, evidence.kind.value, evidence.method.value,
                _timestamp(evidence.observed_at), _timestamp(evidence.collected_at),
                evidence.confidence, evidence.provenance, payload,
            ),
        ).rowcount
        if inserted:
            for item in evidence.measurements:
                self._connection.execute(
                    """INSERT INTO measurements
                       (evidence_id, name, kind, unit, value, window_seconds, reset_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        identifier, item.name, item.kind.value, item.unit,
                        str(item.value) if item.value is not None else None,
                        item.window_seconds, _timestamp(item.reset_at),
                    ),
                )
        return bool(inserted)

    @_serialized
    def save_evidence(self, evidence: Evidence) -> bool:
        """Persist immutable evidence; return false for an idempotent duplicate."""
        if self.read_only:
            raise PermissionError("cannot save through read-only SQLite storage")
        connection = self._connection
        connection.execute("BEGIN IMMEDIATE")
        try:
            inserted = self._insert_evidence(evidence)
            if inserted:
                self._connection.execute(
                    "DELETE FROM assessments WHERE provider = ? AND resource = ? AND scope_id = ?",
                    (evidence.provider, evidence.resource, evidence.scope_id),
                )
            connection.execute("COMMIT")
            return inserted
        except Exception:
            connection.execute("ROLLBACK")
            raise

    @_serialized
    def list_evidence(self, provider: str, resource: str, scope_id: str) -> list[Evidence]:
        """List immutable evidence for an explicit normalized provider scope."""
        normalized_provider = provider.strip().casefold()
        normalized_resource = resource.strip().casefold()
        normalized_scope = scope_id.strip()
        evidence_table = self._connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'evidence_records'"
        ).fetchone()
        if evidence_table is None:
            if normalized_scope != "legacy-unscoped":
                return []
            rows = self._connection.execute(
                "SELECT * FROM observations WHERE provider = ? AND resource = ? "
                "ORDER BY observation_id",
                (normalized_provider, normalized_resource),
            ).fetchall()
            return [_legacy_evidence(_from_row(row)) for row in rows]
        rows = self._connection.execute(
            """SELECT * FROM evidence_records
               WHERE provider = ? AND resource = ? AND scope_id = ?
               ORDER BY evidence_id""",
            (normalized_provider, normalized_resource, normalized_scope),
        ).fetchall()
        result = []
        for row in rows:
            measurements = self._connection.execute(
                "SELECT * FROM measurements WHERE evidence_id = ? ORDER BY name",
                (row["evidence_id"],),
            ).fetchall()
            result.append(
                Evidence(
                    provider=row["provider"],
                    resource=row["resource"],
                    scope_id=row["scope_id"],
                    profile_id=row["profile_id"],
                    kind=EvidenceKind(row["kind"]),
                    method=CollectionMethod(row["method"]),
                    observed_at=datetime.fromisoformat(row["observed_at"]),
                    collected_at=datetime.fromisoformat(row["collected_at"]),
                    confidence=row["confidence"],
                    provenance=row["provenance"],
                    measurements=tuple(
                        Measurement(
                            name=item["name"],
                            kind=MeasurementKind(item["kind"]),
                            unit=item["unit"],
                            value=Decimal(item["value"]) if item["value"] is not None else None,
                            window_seconds=item["window_seconds"],
                            reset_at=datetime.fromisoformat(item["reset_at"])
                            if item["reset_at"] else None,
                        )
                        for item in measurements
                    ),
                )
            )
        result.sort(key=lambda item: (item.collected_at.astimezone(UTC), item.identity))
        return result

    @_serialized
    def get_assessment(self, provider: str, resource: str, scope_id: str) -> Assessment | None:
        """Return the latest explicitly rebuilt assessment for one scope."""
        if not self._has_table("assessments"):
            return None
        row = self._connection.execute(
            """SELECT * FROM assessments
               WHERE provider = ? AND resource = ? AND scope_id = ?""",
            (provider.strip().casefold(), resource.strip().casefold(), scope_id.strip()),
        ).fetchone()
        if row is None:
            return None
        return Assessment(
            provider=row["provider"],
            resource=row["resource"],
            scope_id=row["scope_id"],
            state=AssessmentState(row["state"]),
            evidence_ids=tuple(json.loads(row["evidence_ids"])),
            reason=row["reason"],
            assessed_at=datetime.fromisoformat(row["assessed_at"]),
            max_age=timedelta(seconds=row["max_age_seconds"]),
            limited_at_or_below=row["limited_at_or_below"],
        )

    @_serialized
    def list_assessments(self) -> list[Assessment]:
        """List all persisted scoped assessments in deterministic order."""
        if not self._has_table("assessments"):
            return []
        rows = self._connection.execute(
            "SELECT * FROM assessments ORDER BY provider, resource, scope_id"
        ).fetchall()
        return [
            Assessment(
                provider=row["provider"],
                resource=row["resource"],
                scope_id=row["scope_id"],
                state=AssessmentState(row["state"]),
                evidence_ids=tuple(json.loads(row["evidence_ids"])),
                reason=row["reason"],
                assessed_at=datetime.fromisoformat(row["assessed_at"]),
                max_age=timedelta(seconds=row["max_age_seconds"]),
                limited_at_or_below=row["limited_at_or_below"],
            )
            for row in rows
        ]

    @_serialized
    def rebuild_assessments(
        self,
        *,
        now: datetime,
        max_age: timedelta,
        limited_at_or_below: float = 0.1,
    ) -> int:
        """Rebuild derived scoped assessments atomically from immutable evidence."""
        if self.read_only:
            raise PermissionError("cannot rebuild assessments through read-only SQLite storage")
        if now.utcoffset() is None:
            raise ValueError("now must be timezone-aware with a usable UTC offset")
        if max_age < timedelta(0):
            raise ValueError("max_age cannot be negative")
        if not 0 <= limited_at_or_below <= 1:
            raise ValueError("limited_at_or_below must be between 0 and 1")
        connection = self._connection
        connection.execute("BEGIN IMMEDIATE")
        try:
            groups = connection.execute(
                "SELECT DISTINCT provider, resource, scope_id FROM evidence_records"
            ).fetchall()
            assessments = []
            for group in groups:
                evidence = self.list_evidence(
                    group["provider"], group["resource"], group["scope_id"]
                )
                assessments.append(
                    assess_evidence(
                        evidence,
                        now=now,
                        max_age=max_age,
                        limited_at_or_below=limited_at_or_below,
                    )
                )
            connection.execute("DELETE FROM assessments")
            for assessment in assessments:
                connection.execute(
                    """INSERT INTO assessments
                       (provider, resource, scope_id, state, evidence_ids, reason,
                        assessed_at, max_age_seconds, limited_at_or_below)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        assessment.provider,
                        assessment.resource,
                        assessment.scope_id,
                        assessment.state.value,
                        json.dumps(assessment.evidence_ids, separators=(",", ":")),
                        assessment.reason,
                        _timestamp(assessment.assessed_at),
                        max_age.total_seconds(),
                        limited_at_or_below,
                    ),
                )
            connection.execute("COMMIT")
            return len(assessments)
        except Exception:
            connection.execute("ROLLBACK")
            raise

    def _has_table(self, name: str) -> bool:
        return self._connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
        ).fetchone() is not None

    @_serialized
    def save(self, status: QuotaStatus) -> SaveResult:
        if self.read_only:
            raise PermissionError("cannot save through read-only SQLite storage")
        observation_id = _observation_id(status)
        connection = self._connection
        connection.execute("BEGIN IMMEDIATE")
        try:
            inserted = connection.execute(
                """INSERT OR IGNORE INTO observations (
                    observation_id, provider, resource, quota_limit, used, unit,
                    observed_at, source, confidence, reset_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    observation_id,
                    status.provider,
                    status.resource,
                    status.limit,
                    status.used,
                    status.unit,
                    _timestamp(status.observed_at),
                    status.source.value,
                    status.confidence,
                    _timestamp(status.reset_at),
                ),
            ).rowcount
            current_row = self._resolved_row(status.provider, status.resource)
            current = _from_row(current_row) if current_row else None
            resolved, result = reconcile(current, status)
            if inserted == 0 and result.disposition == SaveDisposition.ACCEPTED:
                result = SaveResult(
                    SaveDisposition.UNCHANGED, "duplicate observation already exists in history"
                )
            elif inserted == 0 and result.disposition == SaveDisposition.RETAINED:
                result = SaveResult(
                    SaveDisposition.RETAINED,
                    "duplicate observation already exists; current status preserved",
                )
            if result.disposition == SaveDisposition.ACCEPTED:
                connection.execute(
                    """INSERT INTO resolved_statuses
                        (provider, resource, winning_observation_id, resolution_reason)
                       VALUES (?, ?, ?, ?)
                       ON CONFLICT(provider, resource) DO UPDATE SET
                           winning_observation_id = excluded.winning_observation_id,
                           resolution_reason = excluded.resolution_reason""",
                    (status.provider, status.resource, observation_id, result.reason),
                )
            connection.execute("COMMIT")
            return result
        except Exception:
            connection.execute("ROLLBACK")
            raise

    def _resolved_row(self, provider: str, resource: str) -> sqlite3.Row | None:
        return self._connection.execute(
            """SELECT o.* FROM resolved_statuses r
               JOIN observations o ON o.observation_id = r.winning_observation_id
               WHERE r.provider = ? AND r.resource = ?""",
            (provider.strip().casefold(), resource.strip().casefold()),
        ).fetchone()

    @_serialized
    def get(self, provider: str, resource: str) -> QuotaStatus | None:
        row = self._resolved_row(provider, resource)
        return _from_row(row) if row else None

    @_serialized
    def list_all(self) -> list[QuotaStatus]:
        rows = self._connection.execute(
            """SELECT o.* FROM resolved_statuses r
               JOIN observations o ON o.observation_id = r.winning_observation_id
               ORDER BY r.provider, r.resource"""
        ).fetchall()
        return [_from_row(row) for row in rows]

    @_serialized
    def list_observations(self, provider: str, resource: str) -> list[QuotaStatus]:
        rows = self._connection.execute(
            """SELECT * FROM observations WHERE provider = ? AND resource = ?
               ORDER BY observation_id""",
            (provider.strip().casefold(), resource.strip().casefold()),
        ).fetchall()
        return [_from_row(row) for row in rows]

    @_serialized
    def get_resolution_reason(self, provider: str, resource: str) -> str | None:
        row = self._connection.execute(
            """SELECT resolution_reason FROM resolved_statuses
               WHERE provider = ? AND resource = ?""",
            (provider.strip().casefold(), resource.strip().casefold()),
        ).fetchone()
        return row["resolution_reason"] if row else None

    @_serialized
    def rebuild(self) -> int:
        if self.read_only:
            raise PermissionError("cannot rebuild through read-only SQLite storage")
        connection = self._connection
        connection.execute("BEGIN IMMEDIATE")
        try:
            rows = connection.execute(
                "SELECT * FROM observations ORDER BY provider, resource, observation_id"
            ).fetchall()
            resolved: dict[tuple[str, str], tuple[QuotaStatus, str, str]] = {}
            for row in rows:
                incoming = _from_row(row)
                key = (incoming.provider, incoming.resource)
                current_entry = resolved.get(key)
                current = current_entry[0] if current_entry else None
                winner, result = reconcile(current, incoming)
                if result.disposition == SaveDisposition.ACCEPTED:
                    resolved[key] = (winner, row["observation_id"], result.reason)

            connection.execute("DELETE FROM resolved_statuses")
            for (provider, resource), (_, observation_id, reason) in resolved.items():
                connection.execute(
                    """INSERT INTO resolved_statuses
                       (provider, resource, winning_observation_id, resolution_reason)
                       VALUES (?, ?, ?, ?)""",
                    (provider, resource, observation_id, reason),
                )
            connection.execute("COMMIT")
            return len(resolved)
        except Exception:
            connection.execute("ROLLBACK")
            raise

    @_serialized
    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._connection.close()

    def __enter__(self) -> "SQLiteStorage":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()


def _legacy_evidence(status: QuotaStatus) -> Evidence:
    """Expose a read-only schema-v1 row through the v2 evidence view."""
    kind = {
        ObservationSource.PROVIDER_REPORTED: EvidenceKind.PROVIDER_REPORTED,
        ObservationSource.OBSERVED: EvidenceKind.OBSERVED,
        ObservationSource.ESTIMATED: EvidenceKind.ESTIMATED,
        ObservationSource.UNKNOWN: EvidenceKind.UNKNOWN,
    }[status.source]
    return Evidence(
        provider=status.provider,
        resource=status.resource,
        scope_id="legacy-unscoped",
        kind=kind,
        method=CollectionMethod.LEGACY_UNKNOWN,
        observed_at=status.observed_at,
        collected_at=status.observed_at,
        confidence=status.confidence,
        measurements=(
            Measurement(
                "limit", MeasurementKind.LIMIT, status.unit, status.limit,
                reset_at=status.reset_at,
            ),
            Measurement(
                "used", MeasurementKind.USED, status.unit, status.used,
                reset_at=status.reset_at,
            ),
        ),
    )
