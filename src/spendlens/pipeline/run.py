"""Run the pipeline: bronze to silver and gold Delta tables.

Bronze comes from landing files (run_pipeline) or from Kafka (spendlens stream).
Silver and gold are rebuilt in full from bronze on every run (overwrite), so running
it twice gives the same result. Tables are named like "silver.orders"; the lake decides
whether that is a folder on your Mac or a Unity Catalog table on Databricks. Data quality
checks run at the end of every build and are recorded in ops.quality_checks; a failed
error-level check stops the run.

Market prices are optional: without a landed price file, the price tables are skipped.
Once they exist, the stream job refreshes gold.price_comparison too.
"""

import logging
from pathlib import Path

from pyspark.sql import SparkSession

from spendlens.pipeline.bronze import read_landing
from spendlens.pipeline.gold import build_gold
from spendlens.pipeline.lake import Lake, as_lake
from spendlens.pipeline.prices import clean_prices, price_comparison, read_prices
from spendlens.pipeline.quality import enforce, price_checks, record_checks, run_checks
from spendlens.pipeline.silver import build_silver

logger = logging.getLogger(__name__)


def build_prices(spark: SparkSession, landing: str, lake: Lake) -> dict[str, int]:
    """Landed price files to bronze and silver market prices; nothing if none are landed."""
    landed = read_prices(spark, landing)
    if landed is None:
        return {}
    counts = {"bronze.market_prices": lake.write(landed, "bronze.market_prices")}
    good, rejected = clean_prices(lake.read(spark, "bronze.market_prices"))
    counts["silver.market_prices"] = lake.write(good, "silver.market_prices")
    counts["silver.market_prices_quarantine"] = lake.write(
        rejected, "silver.market_prices_quarantine"
    )
    return counts


def build_downstream(spark: SparkSession, bronze: str, lake: Lake | Path) -> dict[str, int]:
    """Build every silver and gold table from one bronze table; return their row counts."""
    lake = as_lake(lake)
    counts = {}

    silver = build_silver(lake.read(spark, bronze))
    for name, df in silver.items():
        counts[f"silver.{name}"] = lake.write(df, f"silver.{name}")

    saved_silver = {name: lake.read(spark, f"silver.{name}") for name in silver}
    for name, df in build_gold(saved_silver).items():
        counts[f"gold.{name}"] = lake.write(df, f"gold.{name}")

    results = run_checks(spark, lake, bronze)
    if lake.exists(spark, "silver.market_prices"):
        prices = lake.read(spark, "silver.market_prices")
        comparison = price_comparison(saved_silver["orders"], saved_silver["order_lines"], prices)
        counts["gold.price_comparison"] = lake.write(comparison, "gold.price_comparison")
        results += price_checks(spark, lake)
    record_checks(spark, lake, results)
    enforce(results)
    return counts


def log_counts(counts: dict[str, int]) -> None:
    for table, rows in counts.items():
        logger.info("%s: %d rows", table, rows, extra={"table": table, "rows": rows})


def run_pipeline(spark: SparkSession, landing: str | Path, lake: Lake | Path) -> dict[str, int]:
    """Landing files to bronze, then silver and gold; return every table's row count."""
    lake = as_lake(lake)
    counts = {"bronze.events": lake.write(read_landing(spark, str(landing)), "bronze.events")}
    counts.update(build_prices(spark, str(landing), lake))
    counts.update(build_downstream(spark, "bronze.events", lake))
    log_counts(counts)
    return counts
