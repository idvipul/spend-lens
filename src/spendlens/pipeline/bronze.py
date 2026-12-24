"""Bronze: every landed event exactly as received, plus where and when it was loaded.

Nothing is parsed or dropped here, so any later step can be rerun from bronze.
On Databricks, Auto Loader does this step; locally we read the landing files directly.
"""

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F


def read_landing(spark: SparkSession, landing_dir: str) -> DataFrame:
    """One row per landed line: the raw JSON text, its file and the load time."""
    return (
        spark.read.text(f"{landing_dir.rstrip('/')}/*/*.jsonl")
        .withColumnRenamed("value", "raw")
        .withColumn("_source_file", F.col("_metadata.file_name"))
        .withColumn("_loaded_at", F.current_timestamp())
    )
