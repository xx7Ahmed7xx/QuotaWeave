"""Credential-store interfaces and fail-closed system keyring access."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from typing import Protocol

from quotaweave.profiles import ProviderProfile

SERVICE_NAME = "quotaweave"


class CredentialError(RuntimeError):
    """Base class for safe credential-store failures."""


class CredentialStoreUnavailable(CredentialError):
    """No supported secure system credential store is available."""


class CredentialNotFound(CredentialError):
    """A referenced credential is not present."""


class CredentialStore(Protocol):
    """Secret storage port. Implementations must not log secret values."""

    def set(self, profile_id: str, name: str, value: str) -> None: ...

    def get(self, profile_id: str, name: str) -> str | None: ...

    def delete(self, profile_id: str, name: str) -> None: ...


class SystemCredentialStore:
    """Use an explicitly constructed platform-native keyring backend.

    The backend is constructed directly, without consulting python-keyring's
    user backend configuration. File, null, environment, third-party and
    unknown backends are rejected so a missing OS keyring cannot silently
    become plaintext storage or execute a configured third-party backend.
    """

    def __init__(self) -> None:
        try:
            backend = _native_backend()
        except Exception:
            raise CredentialStoreUnavailable(
                "secure system credential store is unavailable; configure a supported OS store"
            ) from None

        allowed_modules = {
            "win32": "keyring.backends.Windows",
            "darwin": "keyring.backends.macOS",
            "linux": "keyring.backends.SecretService",
        }
        platform = sys.platform
        expected_module = next(
            (module for prefix, module in allowed_modules.items() if platform.startswith(prefix)),
            None,
        )
        if expected_module is None or type(backend).__module__ != expected_module:
            raise CredentialStoreUnavailable(
                "selected keyring backend is not an approved platform credential store"
            )
        self._backend = backend

    def set(self, profile_id: str, name: str, value: str) -> None:
        if not value:
            raise CredentialError("credential value cannot be empty")
        try:
            self._backend.set_password(SERVICE_NAME, _account_name(profile_id, name), value)
        except Exception:
            raise CredentialStoreUnavailable("secure credential store write failed") from None

    def get(self, profile_id: str, name: str) -> str | None:
        try:
            value = self._backend.get_password(SERVICE_NAME, _account_name(profile_id, name))
        except Exception:
            raise CredentialStoreUnavailable("secure credential store read failed") from None
        return value

    def delete(self, profile_id: str, name: str) -> None:
        try:
            account_name = _account_name(profile_id, name)
            if self._backend.get_password(SERVICE_NAME, account_name) is None:
                return
            self._backend.delete_password(SERVICE_NAME, account_name)
        except Exception:
            raise CredentialStoreUnavailable("secure credential store delete failed") from None


def resolve_credential(
    profile: ProviderProfile,
    name: str,
    store: CredentialStore | None = None,
    environ: Mapping[str, str] | None = None,
) -> str:
    """Resolve a profile reference without exposing it in exceptions."""
    reference = profile.credentials.get(name)
    if reference is None:
        raise CredentialNotFound("profile has no reference for the requested credential")
    if reference.source == "environment":
        value = (os.environ if environ is None else environ).get(reference.name)
    elif reference.source == "keyring":
        if store is None:
            raise CredentialStoreUnavailable(
                "keyring credential requires a secure credential store"
            )
        value = store.get(profile.profile_id, reference.name)
    else:  # Defensive in case a custom profile object bypasses config validation.
        raise CredentialError("unsupported credential reference source")
    if not value:
        raise CredentialNotFound("credential reference could not be resolved")
    return value


def _account_name(profile_id: str, name: str) -> str:
    return f"{profile_id}/{name}"


def _native_backend():
    """Load only the built-in backend for the current operating system."""
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring

        return WinVaultKeyring()
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring

        return Keyring()
    if sys.platform.startswith("linux"):
        from keyring.backends.SecretService import Keyring

        return Keyring()
    raise CredentialStoreUnavailable("no supported platform credential store")
