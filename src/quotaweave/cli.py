"""QuotaWeave profile, credential-reference, and quota inspection commands."""

import argparse
import getpass
import json
import re
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path

from quotaweave.credentials import (
    CredentialError,
    SystemCredentialStore,
)
from quotaweave.domain.models import QuotaStatus
from quotaweave.profiles import (
    CredentialReference,
    ProfileConfigError,
    ProfileFile,
    ProviderProfile,
)
from quotaweave.storage.sqlite import SQLiteStorage


def _status_record(status: QuotaStatus) -> dict[str, object]:
    return {
        "provider": status.provider,
        "resource": status.resource,
        "limit": status.limit,
        "used": status.used,
        "remaining": status.remaining,
        "overage": status.overage,
        "unit": status.unit,
        "observed_at": status.observed_at.isoformat(),
        "reset_at": status.reset_at.isoformat() if status.reset_at else None,
        "source": status.source.value,
        "confidence": status.confidence,
        "utilization": status.utilization,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="quotaweave",
        description="Read resolved quota statuses and SQLite observation history.",
    )
    parser.add_argument(
        "--database",
        "-d",
        help="existing SQLite database path for list/show/history (opened read-only)",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list all resolved statuses")
    for name, help_text in (
        ("show", "show one resolved provider/resource status"),
        ("history", "list observations for one provider/resource"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--provider", required=True)
        command.add_argument("--resource", required=True)
    profile_commands = commands.add_parser("profile", help="manage non-secret provider profiles")
    profile_subcommands = profile_commands.add_subparsers(dest="profile_command", required=True)
    profile_add = profile_subcommands.add_parser("add", help="create a provider profile")
    _add_config_argument(profile_add)
    profile_add.add_argument("--id", required=True, dest="profile_id")
    profile_add.add_argument("--provider", required=True)
    profile_add.add_argument("--scope-type", default="unknown")
    profile_add.add_argument("--scope-id")
    profile_list = profile_subcommands.add_parser(
        "list", help="list profiles and credential references"
    )
    _add_config_argument(profile_list)
    profile_remove = profile_subcommands.add_parser("remove", help="remove a profile")
    _add_config_argument(profile_remove)
    profile_remove.add_argument("--id", required=True, dest="profile_id")
    profile_remove.add_argument(
        "--delete-credentials",
        action="store_true",
        help="also delete keyring credentials referenced by the profile",
    )

    credential_commands = commands.add_parser("credential", help="manage profile credentials")
    credential_subcommands = credential_commands.add_subparsers(
        dest="credential_command", required=True
    )
    credential_set = credential_subcommands.add_parser("set", help="set or reference a credential")
    _add_config_argument(credential_set)
    credential_set.add_argument("--profile", required=True)
    credential_set.add_argument("--name", default="api_key")
    credential_source = credential_set.add_mutually_exclusive_group()
    credential_source.add_argument(
        "--environment", help="reference an existing environment variable"
    )
    credential_source.add_argument(
        "--env-file",
        type=Path,
        help="explicitly import one variable into the OS keyring",
    )
    credential_set.add_argument("--variable", help="variable name used with --env-file")
    credential_remove = credential_subcommands.add_parser(
        "remove", help="remove a credential reference"
    )
    _add_config_argument(credential_remove)
    credential_remove.add_argument("--profile", required=True)
    credential_remove.add_argument("--name", default="api_key")
    return parser


def _add_config_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", required=True, help="explicit provider profile JSON path")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the read-only CLI and return a process exit code."""
    args = _parser().parse_args(argv)
    if args.command == "profile":
        return _profile_command(args)
    if args.command == "credential":
        return _credential_command(args)
    if args.database is None:
        print("quotaweave: --database is required for this command", file=sys.stderr)
        return 2
    try:
        with SQLiteStorage(args.database, read_only=True) as storage:
            if args.command == "list":
                records = [_status_record(status) for status in storage.list_all()]
            elif args.command == "show":
                status = storage.get(args.provider, args.resource)
                if status is None:
                    print("quotaweave: status not found", file=sys.stderr)
                    return 1
                records = _status_record(status)
            else:
                records = [
                    _status_record(status)
                    for status in storage.list_observations(args.provider, args.resource)
                ]
    except (OSError, sqlite3.Error, ValueError, RuntimeError) as error:
        print(f"quotaweave: {error}", file=sys.stderr)
        return 2

    print(json.dumps(records, indent=2, sort_keys=True))
    return 0


def _profile_command(args: argparse.Namespace) -> int:
    try:
        profile_file = ProfileFile(args.config)
        config = profile_file.load()
        if args.profile_command == "add":
            if config.get(args.profile_id) is not None:
                raise ProfileConfigError("profile id already exists")
            profile = ProviderProfile(
                profile_id=args.profile_id,
                provider=args.provider,
                scope_type=args.scope_type,
                scope_id=args.scope_id,
            )
            profile_file.save(config.put(profile))
            output: object = _profile_record(profile)
        elif args.profile_command == "list":
            output = [_profile_record(profile) for profile in config.profiles]
        else:
            profile = config.get(args.profile_id)
            if profile is None:
                raise ProfileConfigError("profile not found")
            keyring_refs = [
                reference.name
                for reference in profile.credentials.values()
                if reference.source == "keyring"
            ]
            if keyring_refs and not args.delete_credentials:
                raise ProfileConfigError(
                    "profile has keyring credentials; pass --delete-credentials to remove them"
                )
            if args.delete_credentials:
                store = SystemCredentialStore() if keyring_refs else None
            profile_file.save(config.remove(profile.profile_id))
            if keyring_refs:
                assert store is not None
                try:
                    for keyring_name in keyring_refs:
                        store.delete(profile.profile_id, keyring_name)
                except CredentialError as error:
                    raise CredentialError(
                        "profile removed, but secure credential cleanup may be incomplete"
                    ) from error
            output = {"removed": profile.profile_id}
    except (OSError, ProfileConfigError, CredentialError) as error:
        print(f"quotaweave: {error}", file=sys.stderr)
        return 2
    print(json.dumps(output, indent=2, sort_keys=True))
    return 0


def _credential_command(args: argparse.Namespace) -> int:
    try:
        profile_file = ProfileFile(args.config)
        config = profile_file.load()
        profile = config.get(args.profile)
        if profile is None:
            raise ProfileConfigError("profile not found")
        credentials = dict(profile.credentials)

        if args.credential_command == "set":
            if args.variable is not None and args.env_file is None:
                raise ProfileConfigError("--variable requires --env-file")
            if args.env_file is not None and not args.variable:
                raise ProfileConfigError("--env-file requires --variable")
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", args.name):
                raise ProfileConfigError("credential name must be a valid logical identifier")
            if args.environment:
                reference = CredentialReference("environment", args.environment)
            else:
                reference = CredentialReference("keyring", args.name)
                secret_store = SystemCredentialStore()
                if args.env_file is not None:
                    value = _read_explicit_env_file(args.env_file, args.variable)
                else:
                    value = _read_hidden_credential()
                if not value:
                    raise ProfileConfigError("credential value cannot be empty")
                previous = secret_store.get(profile.profile_id, args.name)
                secret_store.set(profile.profile_id, args.name, value)
            credentials[args.name] = reference
            updated = ProviderProfile(
                profile.profile_id,
                profile.provider,
                credentials,
                profile.scope_type,
                profile.scope_id,
                profile.settings,
            )
            try:
                profile_file.save(config.put(updated))
            except ProfileConfigError:
                if reference.source == "keyring":
                    if previous is None:
                        secret_store.delete(profile.profile_id, args.name)
                    else:
                        secret_store.set(profile.profile_id, args.name, previous)
                raise
            output: object = {
                "profile": profile.profile_id,
                "credential": args.name,
                "source": reference.source,
            }
        else:
            reference = credentials.pop(args.name, None)
            if reference is None:
                raise ProfileConfigError("credential reference not found")
            secret_store = (
                SystemCredentialStore() if reference.source == "keyring" else None
            )
            updated = ProviderProfile(
                profile.profile_id,
                profile.provider,
                credentials,
                profile.scope_type,
                profile.scope_id,
                profile.settings,
            )
            profile_file.save(config.put(updated))
            if reference.source == "keyring":
                try:
                    assert secret_store is not None
                    secret_store.delete(profile.profile_id, reference.name)
                except CredentialError as error:
                    raise CredentialError(
                        "credential reference removed, but secure credential cleanup "
                        "may be incomplete"
                    ) from error
            output = {"profile": profile.profile_id, "credential_removed": args.name}
    except (OSError, ProfileConfigError, CredentialError) as error:
        print(f"quotaweave: {error}", file=sys.stderr)
        return 2
    except (EOFError, KeyboardInterrupt):
        print("quotaweave: credential input cancelled", file=sys.stderr)
        return 2
    print(json.dumps(output, indent=2, sort_keys=True))
    return 0


def _profile_record(profile: ProviderProfile) -> dict[str, object]:
    return {
        "id": profile.profile_id,
        "provider": profile.provider,
        "credentials": {
            name: {"source": reference.source, "name": reference.name}
            for name, reference in sorted(profile.credentials.items())
        },
        "scope": {"type": profile.scope_type, "id": profile.scope_id},
        "settings": profile.settings,
    }


def _read_explicit_env_file(path: Path, variable: str) -> str:
    """Read exactly one named assignment; never evaluate shell or dotenv syntax."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", variable):
        raise ProfileConfigError("invalid environment variable name")
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as error:
        raise ProfileConfigError("cannot read selected environment file") from error
    matches: list[str] = []
    for line in lines:
        candidate = line.strip()
        if candidate.startswith("export "):
            candidate = candidate[7:].lstrip()
        name, separator, value = candidate.partition("=")
        if separator and name.strip() == variable:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            matches.append(value)
    if len(matches) != 1 or not matches[0]:
        raise ProfileConfigError("selected variable must have exactly one non-empty assignment")
    return matches[0]


def _read_hidden_credential() -> str:
    """Prompt twice only on a terminal where input can be hidden."""
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ProfileConfigError(
            "hidden credential input requires an interactive terminal; use an explicit source"
        )
    value = getpass.getpass("Credential value (input hidden): ")
    confirmation = getpass.getpass("Confirm credential value: ")
    if value != confirmation:
        raise ProfileConfigError("credential entries did not match")
    return value


if __name__ == "__main__":
    raise SystemExit(main())
