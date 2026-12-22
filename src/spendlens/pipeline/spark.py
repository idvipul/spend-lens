"""A local Spark session with Delta Lake, set up like the Databricks one.

On Databricks the session already exists; this module is only for your Mac,
tests and CI. Times are kept in UTC, the same as the contracts.
"""

import logging

from pyspark.sql import SparkSession


def kafka_package() -> str:
    """The Kafka reader for this Spark version, downloaded from Maven on first use."""
    import pyspark

    return f"org.apache.spark:spark-sql-kafka-0-10_2.13:{pyspark.__version__}"


def local_spark(
    app_name: str = "spendlens", warehouse_dir: str = "spark-warehouse", with_kafka: bool = False
) -> SparkSession:
    """Start (or reuse) a small local Spark session that can read and write Delta tables.

    with_kafka adds the Kafka reader for streaming; it is a separate download, so plain
    batch runs leave it out.
    """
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
    extra = [kafka_package()] if with_kafka else []
    spark = configure_spark_with_delta_pip(builder, extra_packages=extra).getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    # py4j (the Python to Java bridge) logs every connection at INFO; keep only problems.
    logging.getLogger("py4j").setLevel(logging.WARNING)
    return spark
