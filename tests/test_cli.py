import json
import sqlite3
from datetime import UTC, datetime

from quotaweave.adapters import OpenAIRateLimitAdapter
from quotaweave.cli import main
from quotaweave.domain.models import ObservationSource, QuotaStatus
from quotaweave.storage.sqlite import SQLiteStorage


def status(provider="openai", resource="requests_per_window", used=7):
    return QuotaStatus(
        provider=provider,
        resource=resource,
        limit=60,
        used=used,
        unit="requests",
        observed_at=datetime(2025, 3, 1, tzinfo=UTC),
        source=ObservationSource.PROVIDER_REPORTED,
        confidence=1.0,
    )


def make_database(path):
    with SQLiteStorage(path) as storage:
        storage.save(status())
        storage.save(status(used=9))
        storage.save(status("openai", "tokens_per_window", 4))


def test_list_command_outputs_all_resolved_statuses(tmp_path, capsys):
    database = tmp_path / "quota.db"
    make_database(database)
    result = main(["--database", str(database), "list"])
    output = json.loads(capsys.readouterr().out)
    assert result == 0
    assert len(output) == 2
    assert output[0]["provider"] == "openai"


def test_show_command_outputs_one_status(tmp_path, capsys):
    database = tmp_path / "quota.db"
    make_database(database)
    result = main(
        [
            "--database",
            str(database),
            "show",
            "--provider",
            "OPENAI",
            "--resource",
            "requests_per_window",
        ]
    )
    output = json.loads(capsys.readouterr().out)
    assert result == 0
    assert output["used"] == 9
    assert output["remaining"] == 51


def test_history_command_includes_retained_observations(tmp_path, capsys):
    database = tmp_path / "quota.db"
    make_database(database)
    result = main(
        [
            "--database",
            str(database),
            "history",
            "--provider",
            "openai",
            "--resource",
            "requests_per_window",
        ]
    )
    output = json.loads(capsys.readouterr().out)
    assert result == 0
    assert len(output) == 2


def test_mocked_provider_observation_is_visible_through_cli(tmp_path, capsys):
    database = tmp_path / "provider.db"
    adapter = OpenAIRateLimitAdapter()
    result = adapter.observe(
        {
            "x-ratelimit-limit-requests": "60",
            "x-ratelimit-remaining-requests": "47",
            "x-ratelimit-reset-requests": "1s",
        },
        datetime(2025, 4, 5, 12, tzinfo=UTC),
    )
    with SQLiteStorage(database) as storage:
        for observation in result.observations:
            storage.save(observation)

    assert main(
        [
            "--database",
            str(database),
            "show",
            "--provider",
            "openai",
            "--resource",
            "requests_per_window",
        ]
    ) == 0
    current = json.loads(capsys.readouterr().out)
    assert current["used"] == 13
    assert current["remaining"] == 47

    assert main(
        [
            "--database",
            str(database),
            "history",
            "--provider",
            "openai",
            "--resource",
            "requests_per_window",
        ]
    ) == 0
    history = json.loads(capsys.readouterr().out)
    assert len(history) == 1
    assert history[0]["source"] == "provider_reported"


def test_show_missing_status_returns_error_without_traceback(tmp_path, capsys):
    database = tmp_path / "quota.db"
    make_database(database)
    result = main(
        [
            "--database",
            str(database),
            "show",
            "--provider",
            "missing",
            "--resource",
            "requests",
        ]
    )
    captured = capsys.readouterr()
    assert result == 1
    assert "status not found" in captured.err
    assert captured.out == ""


def test_missing_database_is_not_created(tmp_path, capsys):
    database = tmp_path / "missing.db"
    result = main(["--database", str(database), "list"])
    captured = capsys.readouterr()
    assert result == 2
    assert not database.exists()
    assert "quotaweave:" in captured.err


def test_read_only_storage_does_not_change_database(tmp_path):
    database = tmp_path / "quota.db"
    make_database(database)
    before = database.read_bytes()
    storage = SQLiteStorage(database, read_only=True)
    try:
        try:
            storage.save(status("another", "requests"))
        except PermissionError:
            pass
        else:
            raise AssertionError("read-only storage accepted a save")
        try:
            storage.rebuild()
        except PermissionError:
            pass
        else:
            raise AssertionError("read-only storage accepted a rebuild")
    finally:
        storage.close()
    assert database.read_bytes() == before


def test_read_only_storage_rejects_unsupported_schema_without_migration(tmp_path):
    database = tmp_path / "future.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE schema_info (singleton INTEGER PRIMARY KEY, version INTEGER NOT NULL)"
        )
        connection.execute("INSERT INTO schema_info VALUES (1, 123)")
    with sqlite3.connect(database) as connection:
        before = connection.iterdump()
        state = tuple(before)
    try:
        SQLiteStorage(database, read_only=True)
    except RuntimeError as error:
        assert "not supported" in str(error)
    else:
        raise AssertionError("read-only storage accepted unsupported schema")
    with sqlite3.connect(database) as connection:
        assert tuple(connection.iterdump()) == state
