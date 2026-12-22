"""A local Spark session with Delta Lake, set up like the Databricks one.

On Databricks the session already exists; this module is only for your Mac,
tests and CI. Times are kept in UTC, the same as the contracts.
"""

import logging

from pyspark.sql import SparkSession


def local_spark(
    app_name: str = "spendlens", warehouse_dir: str = "spark-warehouse"
) -> SparkSession:
    """Start (or reuse) a small local Spark session that can read and write Delta tables."""
    from delta import configure_spark_with_delta_pip

    builder = (
        SparkSession.builder.appName(app_name)
        .master("local[2]")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog"
        )
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.sql.warehouse.dir", warehouse_dir)
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
    )
    spark = configure_spark_with_delta_pip(builder).getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    # py4j (the Python to Java bridge) logs every connection at INFO; keep only problems.
    logging.getLogger("py4j").setLevel(logging.WARNING)
    return spark
