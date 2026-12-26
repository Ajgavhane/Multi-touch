"""Command-line entry point: `mta`."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from mta import __version__
from mta.config import DEFAULT_RULES_PATH, ConfigError, load_rules, rules_version


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mta", description="Multi-touch revenue attribution.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("rules-hash", "print the rules_version hash of the attribution rules file"),
        ("validate-config", "check the attribution rules file and report problems"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument(
            "--config",
            type=Path,
            default=DEFAULT_RULES_PATH,
            help=f"path to the rules file (default: {DEFAULT_RULES_PATH})",
        )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        rules = load_rules(args.config)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.command == "rules-hash":
        print(rules_version(rules))
    else:
        print(f"ok: {args.config} is valid (rules_version {rules_version(rules)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
