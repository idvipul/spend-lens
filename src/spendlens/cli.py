"""Command line entry point for SpendLens.

spendlens info
spendlens schemas
spendlens generate --users 200 --months 3
spendlens ingest --source synthetic
spendlens prices
spendlens products
spendlens receipts --user me
spendlens measure-receipts --dataset sroie --limit 25
spendlens pipeline
spendlens register-schema
spendlens publish
spendlens stream
spendlens show gold.monthly_spend --where "user_id = 'u_0001'"
spendlens serve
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

    receipts = subcommands.add_parser(
        "receipts", help="Read receipt photos and PDFs with an AI model and land them as events."
    )
    receipts.add_argument("--files", type=Path, default=Path("data/receipts"))
    receipts.add_argument("--user", default="me", help="whose purchases these are")
    receipts.add_argument("--landing", type=Path, default=Path("data/landing"))
    receipts.add_argument("--quarantine", type=Path, default=Path("data/quarantine"))
    receipts.add_argument("--model", default=os.getenv("SPENDLENS_MODEL", "claude-sonnet-5-6"))
    receipts.add_argument(
        "--sample", action="store_true", help="only write a made-up receipt to try, no AI call"
    )

    measure = subcommands.add_parser(
        "measure-receipts", help="Measure reading accuracy on public, labelled receipts."
    )
    measure.add_argument("--dataset", choices=("sroie", "cord"), default="sroie")
    measure.add_argument("--limit", type=int, default=25)
    measure.add_argument("--folder", type=Path, default=Path("data/eval"))
    measure.add_argument("--model", default=os.getenv("SPENDLENS_MODEL", "claude-sonnet-5-6"))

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

    serve = subcommands.add_parser("serve", help="Run the web API (upload receipts, see spend).")
    serve.add_argument("--host", default=os.getenv("SPENDLENS_HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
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


def with_model(command) -> int:
    """Run command(client) with an Anthropic client, turning setup problems into one clear line."""
    try:
        import anthropic
    except ImportError:
        logger.error("the AI client is not installed, run: pip install -e '.[dev,spark,ai]'")
        return 1
    from spendlens.extract.receipt import make_client

    try:
        return command(make_client())
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
        logger.error("the AI model refused the sign-in: %s", error)
    except anthropic.APIError as error:
        logger.error("the AI model could not be used: %s", error)
    except TypeError as error:  # how the SDK reports that it found no credentials
        if "authentication" not in str(error):
            raise
        logger.error("no AI sign-in found: run `ant auth login` or set ANTHROPIC_API_KEY")
    return 1


def run_receipts(args: argparse.Namespace) -> int:
    """Read every receipt file in a folder and land the ones that add up."""
    from spendlens.extract.receipt import MEDIA_TYPES
    from spendlens.extract.sample import write_sample

    if args.sample:
        print(f"wrote {write_sample(args.files / 'sample-receipt.pdf')}")
        return 0
    files = sorted(p for p in args.files.glob("*") if p.suffix.lower() in MEDIA_TYPES)
    if not files:
        logger.error("no receipts in %s (jpg, png, webp or pdf)", args.files)
        return 1

    def read(client) -> int:
        from spendlens.extract.land import land_receipts

        result = land_receipts(
            client,
            files,
            user_id=args.user,
            landing_dir=args.landing,
            quarantine_dir=args.quarantine,
            model=args.model,
        )
        print(
            f"landed {result.landed}, quarantined {result.quarantined}, "
            f"already read {result.skipped}, failed {result.failed}"
        )
        for name, reason in result.reasons.items():
            print(f"  {name}: {reason}")
        print(f"tokens: {result.input_tokens} in, {result.output_tokens} out")
        return 1 if result.failed else 0

    return with_model(read)


def run_measure(args: argparse.Namespace) -> int:
    """Print how many labelled fields the model reads correctly."""

    def run(client) -> int:
        from spendlens.extract.measure import measure

        result = measure(
            client, args.dataset, limit=args.limit, folder=args.folder, model=args.model
        )
        print(f"{args.dataset}: {result['receipts']} receipts, {result['new']} read now")
        for field, (right, labelled) in result["scores"].items():
            print(f"  {field:<10} {right:>4} of {labelled:<4} {right / labelled:.1%}")
        print(f"tokens: {result['input_tokens']} in, {result['output_tokens']} out")
        print(f"mistakes: {result['mistakes']}")
        return 0

    return with_model(run)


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


def run_serve(host: str, port: int) -> int:
    """Serve the API with uvicorn until stopped (Ctrl+C)."""
    try:
        import uvicorn
    except ImportError:
        logger.error("the web API is not installed, run: pip install -e '.[dev,ai,api]'")
        return 1
    uvicorn.run("spendlens.api.app:create_app", factory=True, host=host, port=port)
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

    if args.command == "receipts":
        return run_receipts(args)

    if args.command == "measure-receipts":
        return run_measure(args)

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

    if args.command == "serve":
        return run_serve(args.host, args.port)

    build_parser().print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
