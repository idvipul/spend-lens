"""Gold: the numbers people ask about, one row per household and month.

- monthly_spend: what each household spent per month, by channel and merchant.
- monthly_fees: what convenience cost them, by merchant and fee type.
Months follow the date on the bill (order_date), which is already India time.
"""

from pyspark.sql import DataFrame
from pyspark.sql import functions as F


def _month():
    """The bill's month as text, like 2026-11."""
    return F.date_format("order_date", "yyyy-MM").alias("month")


def monthly_spend(orders: DataFrame) -> DataFrame:
    return orders.groupBy("user_id", _month(), "channel", "merchant").agg(
        F.count("*").alias("orders"),
        F.sum("item_total").alias("items"),
        F.sum("fees_total").alias("fees"),
        F.sum("taxes").alias("taxes"),
        F.sum("discount").alias("discounts"),
        F.sum("total").alias("total"),
    )


def monthly_fees(fees: DataFrame) -> DataFrame:
    return fees.groupBy("user_id", _month(), "merchant", "fee_type").agg(
        F.countDistinct("event_id").alias("orders"),
        F.sum("amount").alias("amount"),
    )


def build_gold(silver: dict[str, DataFrame]) -> dict[str, DataFrame]:
    return {
        "monthly_spend": monthly_spend(silver["orders"]),
        "monthly_fees": monthly_fees(silver["order_fees"]),
    }
