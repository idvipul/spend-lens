"""Stream events from Kafka into a bronze Delta table with Spark Structured Streaming.

The stream runs with trigger(availableNow=True): it reads everything that arrived
since the last run, writes it, and stops. The checkpoint folder remembers how far it
read in each partition, so the next run starts where this one ended and never loads
a message twice. On Databricks the same code runs as a job, either on a schedule like
this or continuously; Event Hubs takes the place of local Kafka.
"""

import logging
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from spendlens.pipeline.lake import Lake, as_lake

logger = logging.getLogger(__name__)


def event_hubs_options(connection_string: str, *, shaded: bool = True) -> dict[str, str]:
    """Spark Kafka settings to sign in to Event Hubs with a connection string.

    Databricks ships the Kafka client renamed ("shaded") as kafkashaded.org.apache.kafka,
    so its login class needs that prefix there; plain Spark uses org.apache.kafka.
    """
    module = "kafkashaded.org.apache.kafka" if shaded else "org.apache.kafka"
    login = (
        f"{module}.common.security.plain.PlainLoginModule required "
        f'username="$ConnectionString" password="{connection_string}";'
    )
    return {
        "kafka.security.protocol": "SASL_SSL",
        "kafka.sasl.mechanism": "PLAIN",
        "kafka.sasl.jaas.config": login,
    }


def read_kafka(
    spark: SparkSession, bootstrap: str, topic: str, options: dict[str, str] | None = None
) -> DataFrame:
    """Kafka messages in the same three columns as file-based bronze."""
    return (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", bootstrap)
        .option("subscribe", topic)
        .option("startingOffsets", "earliest")  # a new stream starts from the first message
        .options(**(options or {}))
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


def stream_to_bronze(
    spark: SparkSession,
    *,
    bootstrap: str,
    topic: str,
    lake: Lake | Path,
    table: str,
    checkpoint: str | Path,
    kafka_options: dict[str, str] | None = None,
) -> int:
    """Append every new Kafka message to the bronze table; return how many were added."""
    lake = as_lake(lake)
    before = lake.count(spark, table)
    writer = (
        read_kafka(spark, bootstrap, topic, kafka_options)
        .writeStream.outputMode("append")
        .option("checkpointLocation", str(checkpoint))
        .trigger(availableNow=True)
    )
    lake.start_stream(writer, table).awaitTermination()
    added = lake.count(spark, table) - before
    logger.info("streamed %d new events from %s", added, topic, extra={"rows": added})
    return added
