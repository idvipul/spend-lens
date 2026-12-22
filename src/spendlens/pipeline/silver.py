"""Silver: parsed, typed, checked and deduplicated purchases.

- Parse each bronze line with the same shape as the event contract.
- Lines that can't be read go straight to silver quarantine.
- Drop repeated events, keeping the latest copy of each event_id.
- Re-check the totals as a safety net and send failures to silver quarantine.
- Split into three tables: orders, order_lines and order_fees.
"""

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

MONEY = "decimal(12,2)"
AMOUNTS = ("item_total", "taxes", "discount", "round_off", "total")

EVENT_SCHEMA = """
    event_id STRING, event_type STRING, schema_version INT, source STRING,
    source_record_id STRING, user_id STRING, event_time TIMESTAMP, ingested_at TIMESTAMP,
    payload STRUCT<
        order_id: STRING, merchant: STRING, channel: STRING, order_date: DATE, currency: STRING,
        lines: ARRAY<STRUCT<name: STRING, quantity: STRING, unit_price: STRING,
                            line_total: STRING>>,
        fees: ARRAY<STRUCT<type: STRING, amount: STRING>>,
        discount: STRING, taxes: STRING, round_off: STRING, item_total: STRING, total: STRING
    >
"""


def parse_events(bronze: DataFrame) -> DataFrame:
    """Typed columns from the raw JSON; rows that don't parse keep a null event_id."""
    e = F.from_json("raw", EVENT_SCHEMA).alias("e")
    p = "e.payload"
    return bronze.select("raw", "_source_file", "_loaded_at", e).select(
        "raw",
        "_source_file",
        "_loaded_at",
        "e.event_id",
        "e.event_type",
        "e.source",
        "e.user_id",
        "e.event_time",
        "e.ingested_at",
        F.col(f"{p}.order_id").alias("order_id"),
        F.col(f"{p}.merchant").alias("merchant"),
        F.col(f"{p}.channel").alias("channel"),
        F.col(f"{p}.order_date").alias("order_date"),
        F.col(f"{p}.currency").alias("currency"),
        F.col(f"{p}.lines").alias("lines"),
        F.col(f"{p}.fees").alias("fees"),
        *[F.col(f"{p}.{name}").cast(MONEY).alias(name) for name in AMOUNTS],
    )


def deduplicate(events: DataFrame) -> DataFrame:
    """Keep one row per event_id: the most recently ingested copy."""
    latest_first = Window.partitionBy("event_id").orderBy(
        F.col("ingested_at").desc(), F.col("_loaded_at").desc()
    )
    return (
        events.withColumn("_copy", F.row_number().over(latest_first))
        .filter(F.col("_copy") == 1)
        .drop("_copy")
    )


def with_fees_total(events: DataFrame) -> DataFrame:
    fees_total = F.aggregate(
        "fees", F.lit(0).cast(MONEY), lambda acc, fee: (acc + fee["amount"].cast(MONEY)).cast(MONEY)
    )
    return events.withColumn("fees_total", fees_total.cast(MONEY))


def split_valid(events: DataFrame) -> tuple[DataFrame, DataFrame]:
    """Return (valid, rejected). Rejected rows carry a reason."""
    expected = (
        F.col("item_total")
        + F.col("fees_total")
        + F.col("taxes")
        - F.col("discount")
        + F.col("round_off")
    )
    any_amount_missing = F.col("fees_total").isNull()
    for name in AMOUNTS:
        any_amount_missing = any_amount_missing | F.col(name).isNull()
    # Null checks come first: a comparison with a null is null, and when() skips it.
    reason = (
        F.when(
            F.col("event_type").isNull() | (F.col("event_type") != "purchase.record.received"),
            F.lit("not a purchase record"),
        )
        .when(F.col("merchant").isNull() | (F.col("merchant") == ""), F.lit("missing merchant"))
        .when(any_amount_missing, F.lit("missing amount"))
        .when(expected != F.col("total"), F.lit("total does not add up"))
    )
    checked = events.withColumn("reason", reason)
    valid = checked.filter(F.col("reason").isNull()).drop("reason")
    rejected = checked.filter(F.col("reason").isNotNull()).select(
        "raw", "_source_file", "_loaded_at", "reason"
    )
    return valid, rejected


def orders_table(valid: DataFrame) -> DataFrame:
    return valid.select(
        "event_id",
        "source",
        "user_id",
        "order_id",
        "merchant",
        "channel",
        "order_date",
        "event_time",
        "currency",
        "item_total",
        "fees_total",
        "taxes",
        "discount",
        "round_off",
        "total",
        "ingested_at",
    )


def lines_table(valid: DataFrame) -> DataFrame:
    return valid.select(
        "event_id", "order_date", F.posexplode("lines").alias("line_no", "l")
    ).select(
        "event_id",
        (F.col("line_no") + 1).alias("line_no"),
        F.col("l.name").alias("item_name"),
        F.col("l.quantity").cast("decimal(12,3)").alias("quantity"),
        F.col("l.unit_price").cast(MONEY).alias("unit_price"),
        F.col("l.line_total").cast(MONEY).alias("line_total"),
        "order_date",
    )


def fees_table(valid: DataFrame) -> DataFrame:
    return valid.select(
        "event_id", "user_id", "merchant", "order_date", F.explode("fees").alias("f")
    ).select(
        "event_id",
        "user_id",
        "merchant",
        "order_date",
        F.col("f.type").alias("fee_type"),
        F.col("f.amount").cast(MONEY).alias("amount"),
    )


def build_silver(bronze: DataFrame) -> dict[str, DataFrame]:
    """All silver tables from bronze, by name."""
    events = parse_events(bronze)
    unreadable = events.filter(F.col("event_id").isNull()).select(
        "raw", "_source_file", "_loaded_at", F.lit("unreadable event").alias("reason")
    )
    readable = with_fees_total(deduplicate(events.filter(F.col("event_id").isNotNull())))
    valid, rejected = split_valid(readable)
    return {
        "orders": orders_table(valid),
        "order_lines": lines_table(valid),
        "order_fees": fees_table(valid),
        "quarantine": rejected.unionByName(unreadable),
    }
