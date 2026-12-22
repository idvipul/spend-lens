"""Stream events from Kafka into a bronze Delta table with Spark Structured Streaming.

The stream runs with trigger(availableNow=True): it reads everything that arrived
since the last run, writes it, and stops. The checkpoint folder remembers how far it
read in each partition, so the next run starts where this one ended and never loads
a message twice. On Databricks the same code runs as a job, either on a schedule like
this or continuously; Event Hubs takes the place of local Kafka.
"""

import logging
from pathlib import Path

from delta.tables import DeltaTable
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

logger = logging.getLogger(__name__)


def read_kafka(spark: SparkSession, bootstrap: str, topic: str) -> DataFrame:
    """Kafka messages in the same three columns as file-based bronze."""
    return (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", bootstrap)
        .option("subscribe", topic)
        .option("startingOffsets", "earliest")  # a new stream starts from the first message
        .load()
        .select(
            F.col("value").cast("string").alias("raw"),
            # Where the message came from, like kafka://purchase-events/2/1041
            F.format_string("kafka://%s/%d/%d", "topic", "partition", "offset").alias(
                "_source_file"
            ),
            F.current_timestamp().alias("_loaded_at"),
        )
    )


def _rows(spark: SparkSession, path: Path) -> int:
    if not DeltaTable.isDeltaTable(spark, str(path)):
        return 0
    return spark.read.format("delta").load(str(path)).count()


def stream_to_bronze(
    spark: SparkSession, *, bootstrap: str, topic: str, table: Path, checkpoint: Path
) -> int:
    """Append every new Kafka message to the bronze table; return how many were added."""
    before = _rows(spark, table)
    query = (
        read_kafka(spark, bootstrap, topic)
        .writeStream.format("delta")
        .outputMode("append")
        .option("checkpointLocation", str(checkpoint))
        .trigger(availableNow=True)
        .start(str(table))
    )
    query.awaitTermination()
    added = _rows(spark, table) - before
    logger.info("streamed %d new events from %s", added, topic, extra={"rows": added})
    return added
