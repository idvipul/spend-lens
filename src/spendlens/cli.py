"""Command line entry point for SpendLens.

spendlens info
spendlens schemas
spendlens generate --users 200 --months 3
spendlens ingest --source synthetic
spendlens pipeline
"""

import argparse
import logging
import os
from datetime import date
from pathlib import Path

from spendlens import __version__
from spendlens.common.logging import configure_logging

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="spendlens", description="SpendLens command line.")
    parser.add_argument("--version", action="version", version=f"spendlens {__version__}")
    subcommands = parser.add_subparsers(dest="command")
    subcommands.add_parser("info", help="Show the version and environment settings.")

    schemas = subcommands.add_parser("schemas", help="Write the JSON Schema files.")
    schemas.add_argument("--out", type=Path, default=Path("schemas"))

    generate = subcommands.add_parser("generate", help="Write sample Indian purchases.")
    generate.add_argument("--users", type=int, default=200)
    generate.add_argument("--months", type=int, default=3)
    generate.add_argument("--start", type=date.fromisoformat, default=date(2026, 9, 1))
    generate.add_argument("--seed", type=int, default=42)
    generate.add_argument("--out", type=Path, default=Path("data/raw/synthetic"))

    ingest = subcommands.add_parser("ingest", help="Check raw files and land them as events.")
    ingest.add_argument("--source", default="synthetic")
    ingest.add_argument("--raw", type=Path, default=Path("data/raw/synthetic"))
    ingest.add_argument("--landing", type=Path, default=Path("data/landing"))
    ingest.add_argument("--quarantine", type=Path, default=Path("data/quarantine"))

    pipeline = subcommands.add_parser(
        "pipeline", help="Build bronze, silver and gold Delta tables from landed events."
    )
    pipeline.add_argument("--landing", type=Path, default=Path("data/landing"))
    pipeline.add_argument("--lake", type=Path, default=Path("data/lake"))
    return parser


def info() -> str:
    env = os.getenv("SPENDLENS_ENV", "dev")
    data_dir = os.getenv("SPENDLENS_DATA_DIR", "./data")
    return f"spendlens {__version__} | env={env} | data_dir={data_dir}"


def run_local_pipeline(landing: Path, lake: Path) -> int:
    """Start local Spark, build every table and print its row count."""
    if not any(landing.rglob("*.jsonl")):
        logger.error("no landed events in %s, run `make data` first", landing)
        return 1
    try:
        from spendlens.pipeline.run import run_pipeline
        from spendlens.pipeline.spark import local_spark
    except ImportError:
        logger.error("Spark is not installed, run: pip install -e '.[dev,spark]'")
        return 1

    spark = local_spark()
    try:
        counts = run_pipeline(spark, landing, lake)
    finally:
        spark.stop()
    for table, rows in counts.items():
        print(f"{table:<22} {rows:>7} rows")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging()

    if args.command == "info":
        print(info())
        return 0

    if args.command == "schemas":
        from spendlens.contracts.schemas import write_schemas

        for path in write_schemas(args.out):
            print(f"wrote {path}")
        return 0

    if args.command == "generate":
        from spendlens.ingest.synthetic import generate

        counts = generate(
            args.out, users=args.users, months=args.months, start=args.start, seed=args.seed
        )
        print(
            f"wrote {counts['records']} records to {args.out}, planted defects: {counts['defects']}"
        )
        return 0

    if args.command == "ingest":
        from spendlens.ingest.land import land_file

        raw_files = sorted(args.raw.glob("raw-*.jsonl"))
        if not raw_files:
            logger.error("no raw files found in %s", args.raw)
            return 1
        landed = quarantined = 0
        for raw_file in raw_files:
            result = land_file(
                raw_file,
                source=args.source,
                landing_dir=args.landing,
                quarantine_dir=args.quarantine,
            )
            landed += result.landed
            quarantined += result.quarantined
        print(f"landed {landed} events, quarantined {quarantined} records")
        return 0

    if args.command == "pipeline":
        return run_local_pipeline(args.landing, args.lake)

    build_parser().print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
