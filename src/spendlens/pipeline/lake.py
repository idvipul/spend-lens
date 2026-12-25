"""Where the pipeline keeps its tables: folders on your Mac, or Unity Catalog on Databricks.

Every table has a short name, like "bronze.events" or "gold.monthly_spend". A lake turns
that name into a real place:

- PathLake("data/lake")    -> the Delta folder data/lake/bronze/events
- CatalogLake("spendlens") -> the Unity Catalog table spendlens.bronze.events

The bronze, silver and gold code only ever uses the short names, so the same code runs
locally and as a Databricks job.
"""

from dataclasses import dataclass
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql.streaming import DataStreamWriter, StreamingQuery


class Lake:
    """Read, write and stream tables by their short name, like "silver.orders"."""

    def read(self, spark: SparkSession, table: str) -> DataFrame:
        raise NotImplementedError

    def exists(self, spark: SparkSession, table: str) -> bool:
        raise NotImplementedError

    def overwrite(self, df: DataFrame, table: str) -> None:
        raise NotImplementedError

    def append(self, df: DataFrame, table: str) -> None:
        raise NotImplementedError

    def start_stream(self, writer: DataStreamWriter, table: str) -> StreamingQuery:
        raise NotImplementedError

    def write(self, df: DataFrame, table: str) -> int:
        """Replace the table with df and return how many rows it now has."""
        self.overwrite(df, table)
        return self.read(df.sparkSession, table).count()

    def count(self, spark: SparkSession, table: str) -> int:
        return self.read(spark, table).count() if self.exists(spark, table) else 0


@dataclass(frozen=True)
class PathLake(Lake):
    """Delta tables as folders, like data/lake/bronze/events. Used on your Mac and in tests."""

    root: Path

    def path(self, table: str) -> Path:
        layer, _, name = table.partition(".")
        return self.root / layer / name

    def read(self, spark: SparkSession, table: str) -> DataFrame:
        return spark.read.format("delta").load(str(self.path(table)))

    def exists(self, spark: SparkSession, table: str) -> bool:
        return (self.path(table) / "_delta_log").is_dir()

    def overwrite(self, df: DataFrame, table: str) -> None:
        df.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(
            str(self.path(table))
        )

    def append(self, df: DataFrame, table: str) -> None:
        df.write.format("delta").mode("append").save(str(self.path(table)))

    def start_stream(self, writer: DataStreamWriter, table: str) -> StreamingQuery:
        return writer.format("delta").start(str(self.path(table)))


@dataclass(frozen=True)
class CatalogLake(Lake):
    """Unity Catalog tables, like spendlens.bronze.events. Used by the Databricks jobs."""

    catalog: str

    def full_name(self, table: str) -> str:
        return f"{self.catalog}.{table}"

    def read(self, spark: SparkSession, table: str) -> DataFrame:
        return spark.read.table(self.full_name(table))

    def exists(self, spark: SparkSession, table: str) -> bool:
        return spark.catalog.tableExists(self.full_name(table))

    def overwrite(self, df: DataFrame, table: str) -> None:
        df.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(
            self.full_name(table)
        )

    def append(self, df: DataFrame, table: str) -> None:
        df.write.mode("append").saveAsTable(self.full_name(table))

    def start_stream(self, writer: DataStreamWriter, table: str) -> StreamingQuery:
        return writer.toTable(self.full_name(table))


def as_lake(lake: Lake | Path | str) -> Lake:
    """Accept a Lake, or a folder for a PathLake, so local callers can pass a path."""
    return lake if isinstance(lake, Lake) else PathLake(Path(lake))
