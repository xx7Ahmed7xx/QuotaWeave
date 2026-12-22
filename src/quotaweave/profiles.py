"""Versioned, non-secret provider profile configuration."""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any
from urllib.parse import urlsplit

PROFILE_SCHEMA_VERSION = 1
_IDENTIFIER = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")
_ENVIRONMENT_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SECRET_VALUE = re.compile(
    r"(?i)(?:sk[-_][a-z0-9_-]{12,}|AIza[a-z0-9_-]{20,}|gh[pousr]_[a-z0-9]{20,}|bearer\s+\S+)"
)
_SECRET_FIELD_NAMES = {
    "apikey",
    "password",
    "secret",
    "token",
    "accesstoken",
    "refreshtoken",
    "clientsecret",
    "authorization",
    "authtoken",
    "bearertoken",
    "apitoken",
}


class _FrozenDict(dict):
    """JSON-serializable dictionary that rejects mutation after construction."""

    def _immutable(self, *_args, **_kwargs):
        raise TypeError("profile settings are immutable")

    __setitem__ = _immutable
    __delitem__ = _immutable
    clear = _immutable
    pop = _immutable
    popitem = _immutable
    setdefault = _immutable
    update = _immutable
    __ior__ = _immutable


class ProfileConfigError(ValueError):
    """Invalid or unsupported profile configuration."""


@dataclass(frozen=True, slots=True)
class CredentialReference:
    """A reference to a credential held outside the profile file."""

    source: str
    name: str

    def __post_init__(self) -> None:
        if not isinstance(self.source, str) or self.source not in {"keyring", "environment"}:
            raise ProfileConfigError("credential source must be keyring or environment")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ProfileConfigError("credential reference name cannot be empty")
        if self.source == "environment" and not _ENVIRONMENT_NAME.fullmatch(self.name):
            raise ProfileConfigError("environment credential reference must be a variable name")
        if self.source == "keyring" and not _IDENTIFIER.fullmatch(self.name):
            raise ProfileConfigError("keyring credential name must be a logical identifier")
        if _looks_like_secret(self.name):
            raise ProfileConfigError("credential reference cannot contain a credential value")


@dataclass(frozen=True, slots=True)
class ProviderProfile:
    """Non-secret provider, account scope, and credential-reference metadata."""

    profile_id: str
    provider: str
    credentials: Mapping[str, CredentialReference] = field(default_factory=dict)
    scope_type: str = "unknown"
    scope_id: str | None = None
    settings: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.profile_id, str) or not _IDENTIFIER.fullmatch(self.profile_id):
            raise ProfileConfigError("profile id must be 1-64 letters, digits, '.', '_' or '-' ")
        if not isinstance(self.provider, str) or not self.provider.strip():
            raise ProfileConfigError("provider cannot be empty")
        if not isinstance(self.scope_type, str) or not self.scope_type.strip():
            raise ProfileConfigError("scope type cannot be empty")
        if self.scope_id is not None and not isinstance(self.scope_id, str):
            raise ProfileConfigError("scope id must be a string or null")
        if self.scope_id is not None and _looks_like_secret(self.scope_id):
            raise ProfileConfigError("scope id cannot contain a credential value")
        if not isinstance(self.credentials, Mapping):
            raise ProfileConfigError("credentials must be an object")
        for name, reference in self.credentials.items():
            if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name):
                raise ProfileConfigError("credential names must be valid identifiers")
            if not isinstance(reference, CredentialReference):
                raise ProfileConfigError("credentials must contain credential references")
        if not isinstance(self.settings, Mapping):
            raise ProfileConfigError("settings must be an object")
        settings = _thaw_json(self.settings)
        _reject_secret_fields(settings)
        try:
            json.dumps(settings, allow_nan=False)
        except (TypeError, ValueError) as error:
            raise ProfileConfigError("settings must contain only JSON values") from error
        object.__setattr__(self, "profile_id", self.profile_id.casefold())
        object.__setattr__(self, "provider", self.provider.strip().casefold())
        object.__setattr__(self, "scope_type", self.scope_type.strip().casefold())
        if self.scope_id is not None:
            object.__setattr__(self, "scope_id", self.scope_id.strip() or None)
        object.__setattr__(self, "credentials", MappingProxyType(dict(self.credentials)))
        object.__setattr__(self, "settings", _freeze_json(settings))


@dataclass(frozen=True, slots=True)
class ProfileConfig:
    """Validated profile document, version 1."""

    profiles: tuple[ProviderProfile, ...] = ()

    def __post_init__(self) -> None:
        ids = [profile.profile_id for profile in self.profiles]
        if len(ids) != len(set(ids)):
            raise ProfileConfigError("profile ids must be unique")

    def get(self, profile_id: str) -> ProviderProfile | None:
        normalized = profile_id.casefold()
        return next((item for item in self.profiles if item.profile_id == normalized), None)

    def put(self, profile: ProviderProfile) -> ProfileConfig:
        remaining = tuple(item for item in self.profiles if item.profile_id != profile.profile_id)
        return ProfileConfig((*remaining, profile))

    def remove(self, profile_id: str) -> ProfileConfig:
        normalized = profile_id.casefold()
        return ProfileConfig(tuple(item for item in self.profiles if item.profile_id != normalized))

    def to_dict(self) -> dict[str, Any]:
        for profile in self.profiles:
            settings = _thaw_json(profile.settings)
            _reject_secret_fields(settings)
            try:
                json.dumps(settings, allow_nan=False)
            except (TypeError, ValueError) as error:
                raise ProfileConfigError("settings must contain only JSON values") from error
        return {
            "version": PROFILE_SCHEMA_VERSION,
            "profiles": [
                {
                    "id": profile.profile_id,
                    "provider": profile.provider,
                    "credentials": {
                        name: {"source": reference.source, "name": reference.name}
                        for name, reference in sorted(profile.credentials.items())
                    },
                    "scope": {"type": profile.scope_type, "id": profile.scope_id},
                    "settings": _thaw_json(profile.settings),
                }
                for profile in sorted(self.profiles, key=lambda item: item.profile_id)
            ],
        }

    @classmethod
    def from_dict(cls, value: Any) -> ProfileConfig:
        if not isinstance(value, dict) or set(value) != {"version", "profiles"}:
            raise ProfileConfigError("profile file must contain only version and profiles")
        if type(value["version"]) is not int or value["version"] != PROFILE_SCHEMA_VERSION:
            raise ProfileConfigError(
                f"profile schema version {value['version']} is not supported "
                f"(expected {PROFILE_SCHEMA_VERSION})"
            )
        if not isinstance(value["profiles"], list):
            raise ProfileConfigError("profiles must be a list")
        profiles = tuple(_profile_from_dict(item) for item in value["profiles"])
        return cls(profiles)


class ProfileFile:
    """Read and atomically write an explicitly selected profile JSON file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self) -> ProfileConfig:
        try:
            with self.path.open("r", encoding="utf-8") as stream:
                value = json.load(stream, parse_constant=_reject_json_constant)
        except FileNotFoundError:
            return ProfileConfig()
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise ProfileConfigError("cannot read profile file") from error
        return ProfileConfig.from_dict(value)

    def save(self, config: ProfileConfig) -> None:
        parent = self.path.parent
        try:
            parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary_path = tempfile.mkstemp(
                prefix=f".{self.path.name}.", suffix=".tmp", dir=parent
            )
            try:
                if os.name != "nt":
                    os.chmod(temporary_path, 0o600)
                with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
                    json.dump(
                        config.to_dict(), stream, indent=2, sort_keys=True, allow_nan=False
                    )
                    stream.write("\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary_path, self.path)
            except Exception:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
                try:
                    os.unlink(temporary_path)
                except OSError:
                    pass
                raise
        except OSError as error:
            raise ProfileConfigError("cannot write profile file") from error


def _profile_from_dict(value: Any) -> ProviderProfile:
    expected = {"id", "provider", "credentials", "scope", "settings"}
    if not isinstance(value, dict) or set(value) != expected:
        raise ProfileConfigError(
            "each profile must contain id, provider, credentials, scope and settings"
        )
    if not isinstance(value["credentials"], dict):
        raise ProfileConfigError("profile credentials must be an object")
    credentials: dict[str, CredentialReference] = {}
    for name, reference in value["credentials"].items():
        if not isinstance(reference, dict) or set(reference) != {"source", "name"}:
            raise ProfileConfigError("credential entries must contain source and name only")
        if not isinstance(reference["source"], str) or not isinstance(reference["name"], str):
            raise ProfileConfigError("credential source and name must be strings")
        credentials[name] = CredentialReference(reference["source"], reference["name"])
    scope = value["scope"]
    if not isinstance(scope, dict) or set(scope) != {"type", "id"}:
        raise ProfileConfigError("profile scope must contain type and id")
    return ProviderProfile(
        profile_id=value["id"],
        provider=value["provider"],
        credentials=credentials,
        scope_type=scope["type"],
        scope_id=scope["id"],
        settings=value["settings"],
    )


def _reject_secret_fields(value: Any) -> None:
    if isinstance(value, dict):
        for name, child in value.items():
            normalized = re.sub(r"[^a-z0-9]", "", str(name).casefold())
            if normalized in _SECRET_FIELD_NAMES or any(
                marker in normalized for marker in ("apikey", "password", "secret", "authorization")
            ) or ("token" in normalized and not normalized.endswith("tokens")):
                raise ProfileConfigError("settings cannot contain credential values")
            _reject_secret_fields(child)
    elif isinstance(value, list):
        for child in value:
            _reject_secret_fields(child)
    elif isinstance(value, str) and _looks_like_secret(value):
        raise ProfileConfigError("settings cannot contain credential values")


def _freeze_json(value: Any) -> Any:
    if isinstance(value, dict):
        return _FrozenDict({key: _freeze_json(child) for key, child in value.items()})
    if isinstance(value, list):
        return tuple(_freeze_json(child) for child in value)
    return value


def _thaw_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _thaw_json(child) for key, child in value.items()}
    if isinstance(value, (tuple, list)):
        return [_thaw_json(child) for child in value]
    return value


def _looks_like_secret(value: str) -> bool:
    if _SECRET_VALUE.search(value):
        return True
    if "://" in value:
        try:
            parsed = urlsplit(value)
        except ValueError:
            return False
        return parsed.username is not None or parsed.password is not None
    return False


def _reject_json_constant(value: str) -> None:
    raise ProfileConfigError(f"invalid JSON numeric constant: {value}")
