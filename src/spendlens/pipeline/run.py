"""Run the local pipeline: bronze to silver and gold Delta tables.

Bronze comes from landing files (run_pipeline) or from Kafka (spendlens stream).
Silver and gold are rebuilt in full from bronze on every run (overwrite), so running
it twice gives the same result. The Databricks job later does the same steps with
Unity Catalog tables.
"""

import logging
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession

from spendlens.pipeline.bronze import read_landing
from spendlens.pipeline.gold import build_gold
from spendlens.pipeline.silver import build_silver

logger = logging.getLogger(__name__)


def _save(df: DataFrame, path: Path) -> int:
    df.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(str(path))
    return df.sparkSession.read.format("delta").load(str(path)).count()


def build_downstream(spark: SparkSession, bronze_table: Path, lake_dir: Path) -> dict[str, int]:
    """Build every silver and gold table from one bronze table; return their row counts."""
    bronze = spark.read.format("delta").load(str(bronze_table))
    counts = {}

    silver = build_silver(bronze)
    for name, df in silver.items():
        counts[f"silver.{name}"] = _save(df, lake_dir / "silver" / name)

    saved_silver = {
        name: spark.read.format("delta").load(str(lake_dir / "silver" / name)) for name in silver
    }
    for name, df in build_gold(saved_silver).items():
        counts[f"gold.{name}"] = _save(df, lake_dir / "gold" / name)
    return counts


def log_counts(counts: dict[str, int]) -> None:
    for table, rows in counts.items():
        logger.info("%s: %d rows", table, rows, extra={"table": table, "rows": rows})


def run_pipeline(spark: SparkSession, landing_dir: Path, lake_dir: Path) -> dict[str, int]:
    """Landing files to bronze, then silver and gold; return every table's row count."""
    bronze_table = lake_dir / "bronze" / "events"
    counts = {"bronze.events": _save(read_landing(spark, str(landing_dir)), bronze_table)}
    counts.update(build_downstream(spark, bronze_table, lake_dir))
    log_counts(counts)
    return counts
