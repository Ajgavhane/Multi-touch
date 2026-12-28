"""Command-line entry point: `mta`."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from mta import __version__
from mta.config import DEFAULT_RULES_PATH, ConfigError, load_rules, rules_version

SOURCE_SYSTEMS = ("synthetic", "salesforce", "hubspot")
DEFAULT_SYNTHETIC_DIR = Path("data") / "synthetic"


def _default_warehouse() -> Path:
    return Path(os.environ.get("MTA_DUCKDB_PATH", Path("data") / "warehouse.duckdb"))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mta", description="Multi-touch revenue attribution.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("rules-hash", "print the rules_version hash of the attribution rules file"),
        ("validate-config", "check the attribution rules file and report problems"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--config", type=Path, default=DEFAULT_RULES_PATH)

    dbt_vars = commands.add_parser("dbt-vars", help="print the --vars JSON for dbt")
    dbt_vars.add_argument("--config", type=Path, default=DEFAULT_RULES_PATH)
    dbt_vars.add_argument("--source-system", choices=SOURCE_SYSTEMS, default="synthetic")
    dbt_vars.add_argument(
        "--golden-expected",
        type=Path,
        default=None,
        help="expected.csv of the golden fixture; enables the golden_fixture_matches test",
    )

    gen = commands.add_parser("generate", help="write the synthetic dataset as CSVs")
    gen.add_argument("--config", type=Path, default=Path("config") / "generator.yml")
    gen.add_argument("--out", type=Path, default=DEFAULT_SYNTHETIC_DIR)

    load = commands.add_parser("load", help="load generated CSVs into the DuckDB warehouse")
    load.add_argument("--source", choices=("synthetic",), default="synthetic")
    load.add_argument("--input", type=Path, default=DEFAULT_SYNTHETIC_DIR)
    load.add_argument("--warehouse", type=Path, default=None)

    guard = commands.add_parser(
        "assert-synthetic",
        help="fail unless the warehouse holds synthetic data only (run before publishing)",
    )
    guard.add_argument("--warehouse", type=Path, default=None)
    return parser


def _fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 2


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.command in ("rules-hash", "validate-config", "dbt-vars"):
        try:
            rules = load_rules(args.config)
        except ConfigError as exc:
            return _fail(str(exc))
        version = rules_version(rules)
        if args.command == "rules-hash":
            print(version)
        elif args.command == "validate-config":
            print(f"ok: {args.config} is valid (rules_version {version})")
        else:
            payload = {
                "source_system": args.source_system,
                "rules_version": version,
                "rules": rules,
            }
            if args.golden_expected is not None:
                if not args.golden_expected.is_file():
                    return _fail(f"golden expected file not found: {args.golden_expected}")
                payload["golden_expected"] = str(args.golden_expected.resolve())
            print(json.dumps(payload, sort_keys=True, separators=(",", ":")))
        return 0

    if args.command == "generate":
        from mta.generator import generate
        from mta.generator.settings import GeneratorConfigError, load_settings

        try:
            settings = load_settings(args.config)
        except GeneratorConfigError as exc:
            return _fail(str(exc))
        summary = generate(settings, args.out)
        counts = ", ".join(f"{k}={v}" for k, v in summary["row_counts"].items())
        print(f"wrote {args.out}: {counts}; win rate {summary['realized_win_rate']:.1%}")
        return 0

    warehouse = args.warehouse or _default_warehouse()

    if args.command == "assert-synthetic":
        from mta.publish_guard import PublishGuardError, assert_synthetic

        try:
            counts = assert_synthetic(warehouse)
        except PublishGuardError as exc:
            return _fail(str(exc))
        print(f"ok: {warehouse} holds synthetic data only ({sum(counts.values())} canonical rows)")
        return 0

    from mta.load import LoadError, load_synthetic

    try:
        counts = load_synthetic(args.input, warehouse)
    except LoadError as exc:
        return _fail(str(exc))
    print(
        f"loaded raw_synthetic into {warehouse}: "
        + ", ".join(f"{k}={v}" for k, v in counts.items())
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
