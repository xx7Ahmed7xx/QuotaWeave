import sys

import pytest

import quotaweave.credentials as credentials
from quotaweave.credentials import (
    CredentialNotFound,
    CredentialStoreUnavailable,
    SystemCredentialStore,
    resolve_credential,
)
from quotaweave.profiles import CredentialReference, ProviderProfile


class MemoryBackend:
    __module__ = "keyring.backends.Windows"

    def __init__(self):
        self.values = {}

    def set_password(self, service, account, value):
        self.values[(service, account)] = value

    def get_password(self, service, account):
        return self.values.get((service, account))

    def delete_password(self, service, account):
        self.values.pop((service, account), None)


def test_system_store_accepts_only_platform_native_backend(monkeypatch):
    backend = MemoryBackend()
    monkeypatch.setattr(credentials, "_native_backend", lambda: backend)
    monkeypatch.setattr(sys, "platform", "win32")

    store = SystemCredentialStore()
    store.set("profile-a", "api_key", "dummy-test-secret")

    assert store.get("profile-a", "api_key") == "dummy-test-secret"
    store.delete("profile-a", "api_key")
    assert store.get("profile-a", "api_key") is None


def test_system_store_rejects_unknown_or_file_backend(monkeypatch):
    class FileBackend:
        __module__ = "keyring.backends.file"

    monkeypatch.setattr(credentials, "_native_backend", FileBackend)
    monkeypatch.setattr(sys, "platform", "win32")

    with pytest.raises(CredentialStoreUnavailable, match="not an approved"):
        SystemCredentialStore()


def test_system_store_rejects_linux_without_secret_service(monkeypatch):
    backend = MemoryBackend()
    monkeypatch.setattr(credentials, "_native_backend", lambda: backend)
    monkeypatch.setattr(sys, "platform", "linux")

    with pytest.raises(CredentialStoreUnavailable, match="not an approved"):
        SystemCredentialStore()


def test_backend_errors_are_sanitized(monkeypatch):
    secret = "dummy-secret-must-not-appear"

    class BrokenBackend:
        __module__ = "keyring.backends.Windows"

        def set_password(self, _service, _account, _value):
            raise RuntimeError(secret)

    monkeypatch.setattr(credentials, "_native_backend", BrokenBackend)
    monkeypatch.setattr(sys, "platform", "win32")
    store = SystemCredentialStore()

    with pytest.raises(CredentialStoreUnavailable) as raised:
        store.set("profile-a", "api_key", secret)
    assert secret not in str(raised.value)
    assert raised.value.__cause__ is None


def test_resolve_environment_reference_does_not_need_keyring():
    profile = ProviderProfile(
        "openai-personal",
        "openai",
        {"api_key": CredentialReference("environment", "TEST_OPENAI_KEY")},
    )

    result = resolve_credential(
        profile, "api_key", environ={"TEST_OPENAI_KEY": "value"}
    )

    assert result == "value"


def test_missing_environment_credential_is_clear_and_redacted():
    profile = ProviderProfile(
        "openai-personal",
        "openai",
        {"api_key": CredentialReference("environment", "MISSING_TEST_KEY")},
    )
    with pytest.raises(CredentialNotFound, match="could not be resolved") as raised:
        resolve_credential(profile, "api_key", store=object(), environ={})
    assert "MISSING_TEST_KEY" not in str(raised.value)
