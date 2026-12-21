"""QuotaWeave profile, credential-reference, and quota inspection commands."""

import argparse
import getpass
import json
import os
import re
import sqlite3
import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from quotaweave.api import LocalAPIServer
from quotaweave.application import ApplicationError, QuotaWeave
from quotaweave.credentials import CredentialError, SystemCredentialStore
from quotaweave.domain.evidence import Assessment, Evidence
from quotaweave.domain.models import QuotaStatus
from quotaweave.profiles import (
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


def _evidence_record(evidence: Evidence) -> dict[str, object]:
    return {
        "id": evidence.identity,
        "provider": evidence.provider,
        "resource": evidence.resource,
        "scope_id": evidence.scope_id,
        "profile_id": evidence.profile_id,
        "kind": evidence.kind.value,
        "method": evidence.method.value,
        "observed_at": evidence.observed_at.isoformat(),
        "collected_at": evidence.collected_at.isoformat(),
        "confidence": evidence.confidence,
        "provenance": evidence.provenance,
        "measurements": [
            {
                "name": item.name,
                "kind": item.kind.value,
                "unit": item.unit,
                "value": str(item.value) if item.value is not None else None,
                "window_seconds": item.window_seconds,
                "reset_at": item.reset_at.isoformat() if item.reset_at else None,
            }
            for item in evidence.measurements
        ],
    }


def _assessment_record(assessment: Assessment) -> dict[str, object]:
    return {
        "provider": assessment.provider,
        "resource": assessment.resource,
        "scope_id": assessment.scope_id,
        "state": assessment.state.value,
        "evidence_ids": list(assessment.evidence_ids),
        "reason": assessment.reason,
        "assessed_at": assessment.assessed_at.isoformat(),
        "max_age_seconds": assessment.max_age.total_seconds()
        if assessment.max_age is not None else None,
        "limited_at_or_below": assessment.limited_at_or_below,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="quotaweave",
        description="Inspect provider evidence and run explicit quota checks.",
    )
    parser.add_argument(
        "--database",
        "-d",
        help="SQLite path; inspection opens read-only, check/rebuild commands may write",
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
    check_command = commands.add_parser("check", help="run a configured provider quota check")
    check_command.add_argument("--config", required=True, help="explicit profile JSON path")
    check_command.add_argument("--profile", required=True)
    evidence_command = commands.add_parser("evidence", help="list scoped evidence history")
    evidence_command.add_argument("--provider", required=True)
    evidence_command.add_argument("--resource", required=True)
    evidence_command.add_argument("--scope", required=True)
    assessment_command = commands.add_parser("assessment", help="show a scoped assessment")
    assessment_command.add_argument("--provider", required=True)
    assessment_command.add_argument("--resource", required=True)
    assessment_command.add_argument("--scope", required=True)
    rebuild_command = commands.add_parser(
        "rebuild-assessments", help="rebuild scoped assessments from evidence history"
    )
    rebuild_command.add_argument("--max-age-seconds", type=float, required=True)
    rebuild_command.add_argument("--limited-at-or-below", type=float, default=0.1)
    serve_command = commands.add_parser("serve", help="run the local HTTP API")
    serve_command.add_argument("--config", required=True, help="explicit profile JSON path")
    serve_command.add_argument("--host", default="127.0.0.1")
    serve_command.add_argument("--port", type=int, default=8765)
    serve_command.add_argument(
        "--token-env",
        help="name of an environment variable containing a 32+ character bearer token",
    )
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
    """Run QuotaWeave commands through the shared application services."""
    args = _parser().parse_args(argv)
    if args.command == "profile":
        return _profile_command(args)
    if args.command == "credential":
        return _credential_command(args)
    if args.database is None:
        print("quotaweave: --database is required for this command", file=sys.stderr)
        return 2
    if args.command == "serve":
        return _serve_command(args)
    try:
        if args.command in {"check", "rebuild-assessments"}:
            with SQLiteStorage(args.database) as storage:
                service = QuotaWeave(
                    storage=storage,
                    profile_file=ProfileFile(args.config) if args.command == "check" else None,
                )
                if args.command == "check":
                    run = service.check_profile(args.profile)
                    records = {
                        "profile": run.profile_id,
                        "provider": run.result.provider,
                        "state": run.result.state.value,
                        "reason": run.result.reason,
                        "persisted_count": run.persisted_count,
                        "evidence_ids": [item.identity for item in run.result.evidence],
                    }
                else:
                    records = {
                        "rebuilt": service.rebuild_assessments(
                            now=datetime.now(UTC),
                            max_age=timedelta(seconds=args.max_age_seconds),
                            limited_at_or_below=args.limited_at_or_below,
                        )
                    }
        else:
            with SQLiteStorage(args.database, read_only=True) as storage:
                service = QuotaWeave(storage=storage)
                if args.command == "list":
                    records = [_status_record(status) for status in service.list_statuses()]
                elif args.command == "show":
                    status = service.get_status(args.provider, args.resource)
                    if status is None:
                        print("quotaweave: status not found", file=sys.stderr)
                        return 1
                    records = _status_record(status)
                elif args.command == "history":
                    records = [
                        _status_record(status)
                        for status in service.history(args.provider, args.resource)
                    ]
                elif args.command == "evidence":
                    records = [
                        _evidence_record(item)
                        for item in service.evidence(args.provider, args.resource, args.scope)
                    ]
                else:
                    assessment = service.assessment(
                        args.provider, args.resource, args.scope
                    )
                    if assessment is None:
                        print("quotaweave: assessment not found", file=sys.stderr)
                        return 1
                    records = _assessment_record(assessment)
    except (OSError, sqlite3.Error, ValueError, RuntimeError, ApplicationError) as error:
        print(f"quotaweave: {error}", file=sys.stderr)
        return 2

    print(json.dumps(records, indent=2, sort_keys=True))
    if args.command == "check" and records["state"] != "success":
        return 2
    return 0


def _serve_command(args: argparse.Namespace) -> int:
    token = None
    if args.token_env is not None:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", args.token_env):
            print("quotaweave: invalid API token environment-variable name", file=sys.stderr)
            return 2
        token = os.environ.get(args.token_env)
        if not token:
            print("quotaweave: API token environment variable is not set", file=sys.stderr)
            return 2
    try:
        with SQLiteStorage(args.database) as storage:
            service = QuotaWeave(
                storage=storage,
                profile_file=ProfileFile(args.config),
            )
            server = LocalAPIServer(
                service,
                host=args.host,
                port=args.port,
                token=token,
            )
            host, port = server.address
            print(json.dumps({"status": "serving", "host": host, "port": port}))
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                return 0
            finally:
                server.close()
    except (OSError, sqlite3.Error, ValueError, RuntimeError, ApplicationError):
        print("quotaweave: local API could not start", file=sys.stderr)
        return 2
    return 0


def _profile_command(args: argparse.Namespace) -> int:
    try:
        profile_file = ProfileFile(args.config)
        service = QuotaWeave(profile_file=profile_file)
        if args.profile_command == "add":
            profile_exists = any(
                item.profile_id == args.profile_id.casefold()
                for item in service.list_profiles()
            )
            if profile_exists:
                raise ProfileConfigError("profile id already exists")
            profile = ProviderProfile(
                profile_id=args.profile_id,
                provider=args.provider,
                scope_type=args.scope_type,
                scope_id=args.scope_id,
            )
            service.save_profile(profile)
            output: object = _profile_record(profile)
        elif args.profile_command == "list":
            output = [_profile_record(profile) for profile in service.list_profiles()]
        else:
            profile = service.get_profile(args.profile_id)
            if args.delete_credentials and any(
                reference.source == "keyring" for reference in profile.credentials.values()
            ):
                service.credential_store = SystemCredentialStore()
            service.remove_profile(args.profile_id, delete_credentials=args.delete_credentials)
            output = {"removed": profile.profile_id}
    except (OSError, ProfileConfigError, CredentialError, ApplicationError) as error:
        print(f"quotaweave: {error}", file=sys.stderr)
        return 2
    print(json.dumps(output, indent=2, sort_keys=True))
    return 0


def _credential_command(args: argparse.Namespace) -> int:
    try:
        profile_file = ProfileFile(args.config)
        service = QuotaWeave(profile_file=profile_file)
        profile = service.get_profile(args.profile)

        if args.credential_command == "set":
            if args.variable is not None and args.env_file is None:
                raise ProfileConfigError("--variable requires --env-file")
            if args.env_file is not None and not args.variable:
                raise ProfileConfigError("--env-file requires --variable")
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", args.name):
                raise ProfileConfigError("credential name must be a valid logical identifier")
            if args.environment:
                reference = service.configure_credential(
                    profile.profile_id,
                    args.name,
                    environment_variable=args.environment,
                )
            else:
                service.credential_store = SystemCredentialStore()
                if args.env_file is not None:
                    value = _read_explicit_env_file(args.env_file, args.variable)
                else:
                    value = _read_hidden_credential()
                if not value:
                    raise ProfileConfigError("credential value cannot be empty")
                reference = service.configure_credential(
                    profile.profile_id, args.name, value=value
                )
            output: object = {
                "profile": profile.profile_id,
                "credential": args.name,
                "source": reference.source,
            }
        else:
            reference = profile.credentials.get(args.name)
            if reference is not None and reference.source == "keyring":
                service.credential_store = SystemCredentialStore()
            service.remove_credential(profile.profile_id, args.name)
            output = {"profile": profile.profile_id, "credential_removed": args.name}
    except (OSError, ProfileConfigError, CredentialError, ApplicationError) as error:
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
