import json
import sqlite3
from datetime import UTC, datetime

import pytest

import quotaweave.cli as cli
from quotaweave.adapters import OpenAIProjectRateLimitClient, OpenAIRateLimitAdapter
from quotaweave.adapters.http import JsonHttpResponse
from quotaweave.application import QuotaWeave as ApplicationService
from quotaweave.cli import main
from quotaweave.domain.evidence import (
    CollectionMethod,
    Evidence,
    EvidenceKind,
    Measurement,
    MeasurementKind,
)
from quotaweave.domain.models import ObservationSource, QuotaStatus
from quotaweave.profiles import CredentialReference, ProfileConfig, ProfileFile, ProviderProfile
from quotaweave.storage.sqlite import SQLiteStorage


def status(provider="openai", resource="requests_per_window", used=7, limit=60):
    return QuotaStatus(
        provider=provider,
        resource=resource,
        limit=limit,
        used=used,
        unit="requests",
        observed_at=datetime(2025, 3, 1, tzinfo=UTC),
        source=ObservationSource.PROVIDER_REPORTED,
        confidence=1.0,
    )


def test_zero_limit_positive_usage_cli_record_serializes_as_json_null():
    record = cli._status_record(status(used=1, limit=0))
    assert record["utilization"] is None
    assert json.loads(json.dumps(record, allow_nan=False))["utilization"] is None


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


def test_profile_add_and_list_do_not_need_a_database(tmp_path, capsys):
    config = tmp_path / "profiles.json"
    assert main(
        [
            "profile",
            "add",
            "--config",
            str(config),
            "--id",
            "openai-personal",
            "--provider",
            "OpenAI",
            "--scope-type",
            "project",
            "--scope-id",
            "project-alias",
        ]
    ) == 0
    added = json.loads(capsys.readouterr().out)
    assert added["provider"] == "openai"

    assert main(["profile", "list", "--config", str(config)]) == 0
    profiles = json.loads(capsys.readouterr().out)
    assert profiles[0]["id"] == "openai-personal"


def test_credential_environment_reference_is_saved_without_reading_value(tmp_path, capsys):
    config = tmp_path / "profiles.json"
    main(["profile", "add", "--config", str(config), "--id", "p", "--provider", "openai"])
    capsys.readouterr()

    assert main(
        [
            "credential",
            "set",
            "--config",
            str(config),
            "--profile",
            "p",
            "--environment",
            "OPENAI_API_KEY",
        ]
    ) == 0
    output = capsys.readouterr().out
    assert "OPENAI_API_KEY" not in output
    saved = config.read_text(encoding="utf-8")
    assert "OPENAI_API_KEY" in saved
    assert "sk-live-secret" not in saved


def test_explicit_env_file_import_stores_secret_and_never_exports_it(tmp_path, monkeypatch, capsys):
    config = tmp_path / "profiles.json"
    source = tmp_path / ".env"
    secret = "sk-test-secret-value"
    source.write_text(f'OPENAI_API_KEY="{secret}"\n', encoding="utf-8")
    original = source.read_bytes()
    stored = {}

    class FakeStore:
        def set(self, profile_id, name, value):
            stored[(profile_id, name)] = value

        def get(self, profile_id, name):
            return stored.get((profile_id, name))

        def delete(self, profile_id, name):
            stored.pop((profile_id, name), None)

    monkeypatch.setattr(cli, "SystemCredentialStore", FakeStore)
    main(["profile", "add", "--config", str(config), "--id", "p", "--provider", "openai"])
    capsys.readouterr()

    assert main(
        [
            "credential",
            "set",
            "--config",
            str(config),
            "--profile",
            "p",
            "--env-file",
            str(source),
            "--variable",
            "OPENAI_API_KEY",
        ]
    ) == 0
    output = capsys.readouterr().out
    assert secret not in output
    assert secret not in config.read_text(encoding="utf-8")
    assert source.read_bytes() == original
    assert stored[("p", "api_key")] == secret


def test_hidden_prompt_credentials_are_confirmed_and_not_printed(tmp_path, monkeypatch, capsys):
    config = tmp_path / "profiles.json"
    secret = "dummy-hidden-test-value"
    stored = {}

    class FakeStore:
        def set(self, profile_id, name, value):
            stored[(profile_id, name)] = value

        def get(self, profile_id, name):
            return stored.get((profile_id, name))

        def delete(self, profile_id, name):
            stored.pop((profile_id, name), None)

    monkeypatch.setattr(cli, "SystemCredentialStore", FakeStore)
    monkeypatch.setattr(cli, "_read_hidden_credential", lambda: secret)
    main(["profile", "add", "--config", str(config), "--id", "p", "--provider", "openai"])
    capsys.readouterr()

    assert main(
        ["credential", "set", "--config", str(config), "--profile", "p"]
    ) == 0
    output = capsys.readouterr().out
    assert secret not in output
    assert secret not in config.read_text(encoding="utf-8")
    assert stored[("p", "api_key")] == secret


def test_hidden_credential_prompt_refuses_non_terminal(monkeypatch):
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    with pytest.raises(cli.ProfileConfigError, match="interactive terminal"):
        cli._read_hidden_credential()


def test_duplicate_or_malformed_env_file_assignment_is_rejected(tmp_path, monkeypatch, capsys):
    config = tmp_path / "profiles.json"
    source = tmp_path / "settings.env"
    source.write_text(
        "OPENAI_API_KEY=sk-test-first\nOPENAI_API_KEY=sk-test-second\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(cli, "SystemCredentialStore", lambda: object())
    main(["profile", "add", "--config", str(config), "--id", "p", "--provider", "openai"])
    capsys.readouterr()

    result = main(
        [
            "credential",
            "set",
            "--config",
            str(config),
            "--profile",
            "p",
            "--env-file",
            str(source),
            "--variable",
            "OPENAI_API_KEY",
        ]
    )
    captured = capsys.readouterr()
    assert result == 2
    assert "sk-test-first" not in captured.err and "sk-test-second" not in captured.err


def test_profile_remove_requires_explicit_credential_deletion(
    tmp_path, monkeypatch, capsys
):
    config = tmp_path / "profiles.json"
    stored = {("p", "api_key"): "dummy"}

    class FakeStore:
        def delete(self, profile_id, name):
            stored.pop((profile_id, name), None)

    monkeypatch.setattr(cli, "SystemCredentialStore", FakeStore)
    main(["profile", "add", "--config", str(config), "--id", "p", "--provider", "openai"])
    capsys.readouterr()
    # Manually reference an existing test credential without exposing a value.
    from quotaweave.profiles import CredentialReference, ProfileFile

    profiles = ProfileFile(config).load()
    profile = profiles.get("p")
    assert profile is not None
    ProfileFile(config).save(
        profiles.put(
            type(profile)(
                profile.profile_id,
                profile.provider,
                {"api_key": CredentialReference("keyring", "api_key")},
                profile.scope_type,
                profile.scope_id,
                profile.settings,
            )
        )
    )

    result = main(["profile", "remove", "--config", str(config), "--id", "p"])
    captured = capsys.readouterr()
    assert result == 2
    assert "--delete-credentials" in captured.err
    assert stored
    assert ProfileFile(config).load().get("p") is not None

    assert main(
        ["profile", "remove", "--config", str(config), "--id", "p", "--delete-credentials"]
    ) == 0
    capsys.readouterr()
    assert not stored
    assert ProfileFile(config).load().profiles == ()


def test_credential_remove_deletes_reference_and_secure_value(tmp_path, monkeypatch, capsys):
    from quotaweave.profiles import CredentialReference, ProfileFile

    config = tmp_path / "profiles.json"
    stored = {("p", "api_key"): "dummy"}

    class FakeStore:
        def delete(self, profile_id, name):
            stored.pop((profile_id, name), None)

    monkeypatch.setattr(cli, "SystemCredentialStore", FakeStore)
    main(["profile", "add", "--config", str(config), "--id", "p", "--provider", "openai"])
    capsys.readouterr()
    profile_file = ProfileFile(config)
    profiles = profile_file.load()
    profile = profiles.get("p")
    assert profile is not None
    profile_file.save(
        profiles.put(
            type(profile)(
                profile.profile_id,
                profile.provider,
                {"api_key": CredentialReference("keyring", "api_key")},
                profile.scope_type,
                profile.scope_id,
                profile.settings,
            )
        )
    )

    assert main(
        ["credential", "remove", "--config", str(config), "--profile", "p"]
    ) == 0
    capsys.readouterr()
    assert not stored
    assert profile_file.load().get("p").credentials == {}


def test_check_command_uses_application_service_and_never_prints_credentials(
    tmp_path, monkeypatch, capsys
):
    config_path = tmp_path / "profiles.json"
    database = tmp_path / "check.sqlite3"
    secret = "cli-admin-credential-sentinel"
    profile = ProviderProfile(
        "p",
        "openai",
        {"admin_api_key": CredentialReference("environment", "OPENAI_ADMIN_KEY")},
        "project",
        "project-test",
    )
    ProfileFile(config_path).save(ProfileConfig((profile,)))
    monkeypatch.setenv("OPENAI_ADMIN_KEY", secret)

    class FakeTransport:
        def get(self, url, *, headers, timeout):
            assert headers["Authorization"] == f"Bearer {secret}"
            return JsonHttpResponse(
                200,
                {},
                b'{"data":[{"model":"gpt-test","max_requests_per_1_minute":60}]}',
            )

    client = OpenAIProjectRateLimitClient(transport=FakeTransport(), sleep=lambda _: None)
    monkeypatch.setattr(
        cli,
        "QuotaWeave",
        lambda **kwargs: ApplicationService(**kwargs, openai_client=client),
    )
    result = main(
        [
            "--database",
            str(database),
            "check",
            "--config",
            str(config_path),
            "--profile",
            "p",
        ]
    )
    captured = capsys.readouterr()
    assert result == 0
    assert secret not in captured.out
    assert secret not in captured.err
    assert json.loads(captured.out)["persisted_count"] == 1
    with SQLiteStorage(database, read_only=True) as storage:
        assert len(
            storage.list_evidence("openai", "model:gpt-test", "project:project-test")
        ) == 1


def test_evidence_and_assessment_cli_commands_use_scoped_service(tmp_path, capsys):
    database = tmp_path / "scoped.sqlite3"
    now = datetime.now(UTC)
    evidence = Evidence(
        provider="openai",
        resource="model:gpt-test",
        scope_id="project:proj-test",
        kind=EvidenceKind.PROVIDER_REPORTED,
        method=CollectionMethod.RESPONSE_HEADER,
        observed_at=now,
        collected_at=now,
        confidence=1.0,
        measurements=(
            Measurement("limit", MeasurementKind.LIMIT, "requests", 100),
            Measurement("used", MeasurementKind.USED, "requests", 50),
        ),
    )
    with SQLiteStorage(database) as storage:
        storage.save_evidence(evidence)

    result = main(
        [
            "--database", str(database), "evidence", "--provider", "openai",
            "--resource", "model:gpt-test", "--scope", "project:proj-test",
        ]
    )
    assert result == 0
    assert json.loads(capsys.readouterr().out)[0]["kind"] == "provider_reported"

    assert main(
        ["--database", str(database), "rebuild-assessments", "--max-age-seconds", "60"]
    ) == 0
    assert json.loads(capsys.readouterr().out)["rebuilt"] == 1
    assert main(
        [
            "--database", str(database), "assessment", "--provider", "openai",
            "--resource", "model:gpt-test", "--scope", "project:proj-test",
        ]
    ) == 0
    assessment = json.loads(capsys.readouterr().out)
    assert assessment["state"] == "available"
    assert assessment["max_age_seconds"] == 60


def test_serve_requires_explicit_api_token_for_non_loopback_bind(tmp_path, capsys):
    config_path = tmp_path / "profiles.json"
    database = tmp_path / "api.sqlite3"
    result = main(
        [
            "--database", str(database), "serve", "--config", str(config_path),
            "--host", "0.0.0.0", "--port", "0",
        ]
    )
    captured = capsys.readouterr()
    assert result == 2
    assert "local API could not start" in captured.err
    assert "token" not in captured.out


def test_serve_requires_named_token_environment_variable(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("QUOTAWEAVE_TEST_API_TOKEN", raising=False)
    database = tmp_path / "api.sqlite3"
    result = main(
        [
            "--database", str(database), "serve", "--config", str(tmp_path / "profiles.json"),
            "--token-env", "QUOTAWEAVE_TEST_API_TOKEN",
        ]
    )
    captured = capsys.readouterr()
    assert result == 2
    assert "environment variable is not set" in captured.err
    assert not database.exists()
