"""Command line entry point for SpendLens.

spendlens info
spendlens schemas
spendlens generate --users 200 --months 3
spendlens ingest --source synthetic
spendlens prices
spendlens products
spendlens pipeline
spendlens register-schema
spendlens publish
spendlens stream
spendlens show gold.monthly_spend --where "user_id = 'u_0001'"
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

    prices = subcommands.add_parser("prices", help="Download India's retail food prices.")
    prices.add_argument("--landing", type=Path, default=Path("data/landing"))

    products = subcommands.add_parser(
        "products", help="Download packaged foods sold in India from Open Food Facts."
    )
    products.add_argument("--landing", type=Path, default=Path("data/landing"))

    pipeline = subcommands.add_parser(
        "pipeline", help="Build bronze, silver and gold Delta tables from landed events."
    )
    pipeline.add_argument("--landing", type=Path, default=Path("data/landing"))
    pipeline.add_argument("--lake", type=Path, default=Path("data/lake"))

    register = subcommands.add_parser(
        "register-schema", help="Register the event JSON Schema in the schema registry."
    )
    register.add_argument("--schema", type=Path, default=Path("schemas/event_envelope.v1.json"))
    register.add_argument("--topic", default="purchase-events")

    publish = subcommands.add_parser("publish", help="Send landed events to Kafka.")
    publish.add_argument("--landing", type=Path, default=Path("data/landing"))
    publish.add_argument("--topic", default="purchase-events")

    stream = subcommands.add_parser(
        "stream", help="Read new Kafka events into bronze, then rebuild silver and gold."
    )
    stream.add_argument("--topic", default="purchase-events")
    stream.add_argument("--lake", type=Path, default=Path("data/lake"))

    show = subcommands.add_parser(
        "show", help="Print rows of a lake table, like gold.monthly_spend."
    )
    show.add_argument("table", help="layer.table, for example silver.orders")
    show.add_argument("--lake", type=Path, default=Path("data/lake"))
    show.add_argument("--where", help="a SQL filter, for example \"merchant = 'QuickCart'\"")
    show.add_argument("--limit", type=int, default=20)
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
        print(f"{table:<32} {rows:>7} rows")
    return 0


def run_stream(topic: str, lake: Path) -> int:
    """Read new Kafka events into bronze with Spark streaming, then rebuild silver and gold."""
    from spendlens.ingest.kafka import BOOTSTRAP
    from spendlens.pipeline.run import build_downstream, log_counts
    from spendlens.pipeline.spark import local_spark
    from spendlens.pipeline.stream import stream_to_bronze

    spark = local_spark(with_kafka=True)
    try:
        added = stream_to_bronze(
            spark,
            bootstrap=BOOTSTRAP,
            topic=topic,
            lake=lake,
            table="bronze.kafka_events",
            checkpoint=lake / "_checkpoints" / "bronze_kafka_events",
        )
        counts = {"bronze.kafka_events (new)": added}
        counts.update(build_downstream(spark, "bronze.kafka_events", lake))
    finally:
        spark.stop()
    log_counts(counts)
    for table, rows in counts.items():
        print(f"{table:<32} {rows:>7} rows")
    return 0


def show_table(table: str, lake: Path, where: str | None, limit: int) -> int:
    """Print rows of one lake table, so you can look without opening PySpark."""
    layer, _, name = table.partition(".")
    path = lake / layer / name
    if not (path / "_delta_log").is_dir():
        logger.error("no table at %s, run `make pipeline` first", path)
        return 1
    from spendlens.pipeline.spark import local_spark

    spark = local_spark()
    try:
        df = spark.read.format("delta").load(str(path))
        if where:
            df = df.where(where)
        df.show(limit, truncate=False)
    finally:
        spark.stop()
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

    if args.command == "prices":
        from spendlens.ingest.prices import download_prices

        path = download_prices(args.landing)
        print(f"landed {path} ({path.stat().st_size / 1e6:.1f} MB)")
        return 0

    if args.command == "products":
        from spendlens.ingest.products import download_products

        path, count = download_products(args.landing)
        print(f"landed {count} products in {path}")
        return 0

    if args.command == "pipeline":
        return run_local_pipeline(args.landing, args.lake)

    if args.command == "register-schema":
        from spendlens.ingest.kafka import register_schema

        schema_id = register_schema(args.schema, topic=args.topic)
        print(f"registered {args.schema} for {args.topic} as schema id {schema_id}")
        return 0

    if args.command == "publish":
        from spendlens.ingest.kafka import publish_events

        sent = publish_events(args.landing, topic=args.topic)
        print(f"sent {sent} events to {args.topic}")
        return 0

    if args.command == "stream":
        return run_stream(args.topic, args.lake)

    if args.command == "show":
        return show_table(args.table, args.lake, args.where, args.limit)

    build_parser().print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
