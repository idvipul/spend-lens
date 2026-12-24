"""Entry points for the Databricks jobs (see resources/jobs.yml).

Each job runs one function from the spendlens wheel on a Databricks cluster. The cluster
already has a Spark session and Delta Lake; tables live in Unity Catalog, under the
catalog given with --catalog, and secrets come from the Key Vault-backed secret scope.

  spendlens-batch   landing files in Azure storage -> bronze.events -> silver -> gold
  spendlens-stream  Event Hubs -> bronze.kafka_events -> silver -> gold
"""

import argparse
import logging

from spendlens.common.logging import configure_logging

logger = logging.getLogger(__name__)


def _spark():
    from pyspark.sql import SparkSession

    return SparkSession.builder.getOrCreate()


def _secret(spark, scope: str, key: str) -> str:
    """Read a secret from a Databricks secret scope. Only works on a Databricks cluster."""
    from pyspark.dbutils import DBUtils

    return DBUtils(spark).secrets.get(scope=scope, key=key)


def batch(argv: list[str] | None = None) -> None:
    """Landing files to bronze, silver and gold Unity Catalog tables."""
    parser = argparse.ArgumentParser(prog="spendlens-batch")
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--landing", required=True, help="abfss://landing@<account>...")
    args = parser.parse_args(argv)
    configure_logging()

    from spendlens.pipeline.lake import CatalogLake
    from spendlens.pipeline.run import run_pipeline

    run_pipeline(_spark(), args.landing, CatalogLake(args.catalog))


def stream(argv: list[str] | None = None) -> None:
    """New Event Hubs messages to bronze, then silver and gold Unity Catalog tables."""
    parser = argparse.ArgumentParser(prog="spendlens-stream")
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--bootstrap", required=True, help="<namespace>...:9093")
    parser.add_argument("--topic", default="purchase-events")
    parser.add_argument("--checkpoint", required=True, help="abfss://checkpoints@<account>...")
    parser.add_argument("--secret-scope", default="spendlens")
    parser.add_argument("--secret", default="eventhubs-consumer-connection")
    args = parser.parse_args(argv)
    configure_logging()

    from spendlens.pipeline.lake import CatalogLake
    from spendlens.pipeline.run import build_downstream, log_counts
    from spendlens.pipeline.stream import event_hubs_options, stream_to_bronze

    spark = _spark()
    lake = CatalogLake(args.catalog)
    connection = _secret(spark, args.secret_scope, args.secret)
    added = stream_to_bronze(
        spark,
        bootstrap=args.bootstrap,
        topic=args.topic,
        lake=lake,
        table="bronze.kafka_events",
        checkpoint=args.checkpoint,
        kafka_options={**event_hubs_options(connection), "kafka.group.id": "spark-bronze"},
    )
    counts = {"bronze.kafka_events (new)": added}
    counts.update(build_downstream(spark, "bronze.kafka_events", lake))
    log_counts(counts)
