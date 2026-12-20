"""Read-only command-line inspection of SQLite-backed quota statuses."""

import argparse
import json
import sqlite3
import sys
from collections.abc import Sequence

from quotaweave.domain.models import QuotaStatus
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
        required=True,
        help="existing SQLite database path (opened read-only)",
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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the read-only CLI and return a process exit code."""
    args = _parser().parse_args(argv)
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


if __name__ == "__main__":
    raise SystemExit(main())
