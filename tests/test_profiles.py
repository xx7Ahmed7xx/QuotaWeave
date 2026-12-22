import json
import os

import pytest

from quotaweave.profiles import (
    CredentialReference,
    ProfileConfig,
    ProfileConfigError,
    ProfileFile,
    ProviderProfile,
)


def test_profile_file_round_trips_profile_and_credential_references(tmp_path):
    path = tmp_path / "profiles.json"
    config = ProfileConfig(
        (
            ProviderProfile(
                "personal-openai",
                "OpenAI",
                {"api_key": CredentialReference("keyring", "api_key")},
                "project",
                "project-alias",
                {"region": "global"},
            ),
        )
    )

    ProfileFile(path).save(config)
    loaded = ProfileFile(path).load()

    assert loaded == config
    assert "api_key" in path.read_text(encoding="utf-8")
    assert "secret-value" not in path.read_text(encoding="utf-8")
    if __import__("os").name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600


def test_profile_config_rejects_raw_credential_fields():
    value = {
        "version": 1,
        "profiles": [
            {
                "id": "openai-personal",
                "provider": "openai",
                "credentials": {},
                "scope": {"type": "unknown", "id": None},
                "settings": {"api_key": "do-not-accept"},
            }
        ],
    }
    with pytest.raises(ProfileConfigError, match="credential values"):
        ProfileConfig.from_dict(value)


def test_profile_settings_allow_non_secret_token_measurements():
    profile = ProviderProfile("local-model", "ollama", settings={"max_output_tokens": 2048})
    assert profile.settings["max_output_tokens"] == 2048

    with pytest.raises(ProfileConfigError, match="credential values"):
        ProviderProfile("local-model", "ollama", settings={"auth_token": "secret"})


def test_profile_settings_are_defensively_copied_and_immutable():
    settings = {"region": "global", "nested": {"mode": "safe"}}
    profile = ProviderProfile("p", "provider", settings=settings)
    settings["region"] = "changed"
    settings["nested"]["mode"] = "changed"
    assert profile.settings["region"] == "global"
    assert profile.settings["nested"]["mode"] == "safe"
    with pytest.raises(TypeError):
        profile.settings["region"] = "changed"
    with pytest.raises(TypeError):
        profile.settings["nested"]["mode"] = "changed"


def test_profile_serialization_revalidates_mutated_secret_shaped_fields(tmp_path):
    profile = ProviderProfile("p", "provider", settings={"region": "global"})
    object.__setattr__(profile, "settings", {"nested": {"api_key": "sentinel-only"}})
    with pytest.raises(ProfileConfigError, match="credential values"):
        ProfileConfig((profile,)).to_dict()
    with pytest.raises(ProfileConfigError, match="credential values"):
        ProfileFile(tmp_path / "should-not-be-created.json").save(ProfileConfig((profile,)))
    assert not (tmp_path / "should-not-be-created.json").exists()


def test_profile_settings_reject_known_key_shapes_and_secret_url_userinfo():
    with pytest.raises(ProfileConfigError, match="credential values"):
        ProviderProfile("openai-personal", "openai", settings={"endpoint": "https://u:p@host"})
    with pytest.raises(ProfileConfigError, match="credential values"):
        ProviderProfile(
            "openai-personal",
            "openai",
            settings={"custom": "sk-proj-abcdefghijklmnop"},
        )


def test_profile_config_rejects_plaintext_top_level_credentials():
    value = {
        "version": 1,
        "profiles": [
            {
                "id": "openai-personal",
                "provider": "openai",
                "credentials": {"api_key": "raw-secret-value"},
                "scope": {"type": "unknown", "id": None},
                "settings": {},
            }
        ],
    }
    with pytest.raises(ProfileConfigError, match="source and name"):
        ProfileConfig.from_dict(value)


def test_profile_schema_version_and_duplicate_ids_are_rejected():
    with pytest.raises(ProfileConfigError, match="not supported"):
        ProfileConfig.from_dict({"version": 2, "profiles": []})

    profile = ProviderProfile("openai-a", "openai")
    with pytest.raises(ProfileConfigError, match="unique"):
        ProfileConfig((profile, profile))


def test_profile_ids_are_casefolded_and_update_is_deterministic():
    first = ProviderProfile("OpenAI-A", "OpenAI")
    replacement = ProviderProfile("openai-a", "openai", scope_type="project")

    config = ProfileConfig().put(first).put(replacement)

    assert len(config.profiles) == 1
    assert config.get("OPENAI-A") == replacement
    assert config.remove("openai-a").profiles == ()


def test_multiple_profiles_and_account_scopes_remain_distinct():
    personal = ProviderProfile("openai-personal", "openai", scope_type="project", scope_id="p1")
    work = ProviderProfile("openai-work", "openai", scope_type="organization", scope_id="org1")

    config = ProfileConfig((personal, work))

    assert config.get("openai-personal").scope_id == "p1"
    assert config.get("openai-work").scope_id == "org1"


def test_environment_reference_validates_variable_name():
    with pytest.raises(ProfileConfigError, match="variable name"):
        CredentialReference("environment", "OPENAI-KEY")


def test_profile_file_write_is_valid_json(tmp_path):
    path = tmp_path / "profiles.json"
    ProfileFile(path).save(ProfileConfig())
    assert json.loads(path.read_text(encoding="utf-8")) == {"profiles": [], "version": 1}


@pytest.mark.skipif(os.name == "nt", reason="Windows file ACLs do not use POSIX mode bits")
def test_profile_file_is_owner_only_on_posix(tmp_path):
    path = tmp_path / "profiles.json"

    ProfileFile(path).save(ProfileConfig())

    assert path.stat().st_mode & 0o777 == 0o600
