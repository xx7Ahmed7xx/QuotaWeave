"""SQLite persistence with immutable observation history and resolved statuses."""

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from quotaweave.domain.models import ObservationSource, QuotaStatus
from quotaweave.storage.contract import SaveDisposition, SaveResult
from quotaweave.storage.memory import reconcile

SCHEMA_VERSION = 1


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
        if read_only:
            if self.database == ":memory:":
                raise ValueError("read-only mode requires an existing file database")
            database_uri = f"{Path(self.database).resolve().as_uri()}?mode=ro"
            self._connection = sqlite3.connect(
                database_uri, uri=True, isolation_level=None
            )
        else:
            self._connection = sqlite3.connect(self.database, isolation_level=None)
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
        if row is None or row["version"] != SCHEMA_VERSION:
            version = row["version"] if row else "missing"
            raise RuntimeError(
                f"read-only database schema version {version} is not supported "
                f"(expected {SCHEMA_VERSION})"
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
            "INSERT INTO schema_info(singleton, version) VALUES (1, ?)", (SCHEMA_VERSION,)
        )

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

    def get(self, provider: str, resource: str) -> QuotaStatus | None:
        row = self._resolved_row(provider, resource)
        return _from_row(row) if row else None

    def list_all(self) -> list[QuotaStatus]:
        rows = self._connection.execute(
            """SELECT o.* FROM resolved_statuses r
               JOIN observations o ON o.observation_id = r.winning_observation_id
               ORDER BY r.provider, r.resource"""
        ).fetchall()
        return [_from_row(row) for row in rows]

    def list_observations(self, provider: str, resource: str) -> list[QuotaStatus]:
        rows = self._connection.execute(
            """SELECT * FROM observations WHERE provider = ? AND resource = ?
               ORDER BY observation_id""",
            (provider.strip().casefold(), resource.strip().casefold()),
        ).fetchall()
        return [_from_row(row) for row in rows]

    def get_resolution_reason(self, provider: str, resource: str) -> str | None:
        row = self._connection.execute(
            """SELECT resolution_reason FROM resolved_statuses
               WHERE provider = ? AND resource = ?""",
            (provider.strip().casefold(), resource.strip().casefold()),
        ).fetchone()
        return row["resolution_reason"] if row else None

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

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._connection.close()

    def __enter__(self) -> "SQLiteStorage":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()
