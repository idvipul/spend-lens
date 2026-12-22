"""Run the whole local pipeline: landing files to bronze, silver and gold Delta tables.

Each table is rebuilt in full on every run (overwrite), so running it twice gives the
same result. The Databricks job later does the same steps with Unity Catalog tables.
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


def run_pipeline(spark: SparkSession, landing_dir: Path, lake_dir: Path) -> dict[str, int]:
    """Build every table and return its row count."""
    counts = {
        "bronze.events": _save(
            read_landing(spark, str(landing_dir)), lake_dir / "bronze" / "events"
        )
    }
    bronze = spark.read.format("delta").load(str(lake_dir / "bronze" / "events"))

    silver = build_silver(bronze)
    for name, df in silver.items():
        counts[f"silver.{name}"] = _save(df, lake_dir / "silver" / name)

    saved_silver = {
        name: spark.read.format("delta").load(str(lake_dir / "silver" / name)) for name in silver
    }
    for name, df in build_gold(saved_silver).items():
        counts[f"gold.{name}"] = _save(df, lake_dir / "gold" / name)

    for table, rows in counts.items():
        logger.info("%s: %d rows", table, rows, extra={"table": table, "rows": rows})
    return counts
