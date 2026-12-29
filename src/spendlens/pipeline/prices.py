"""Market prices: what groceries cost across India, next to what each household paid.

bronze.market_prices             the landed CSV as received, every column as text
silver.market_prices             typed retail prices in rupees, one per month, zone and commodity
silver.market_prices_quarantine  retail rows without a usable date or price, with the reason
gold.price_comparison            per household, month and commodity: paid against market price

Only groceries that clearly match a commodity are compared (see MATCHES). Items sold by the
piece, like eggs, and different grades, like basmati against ordinary rice, are left out
rather than compared wrongly. Prices paid leave out delivery and other fees.
"""

import logging
from decimal import Decimal

from pyspark.errors import AnalysisException
from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

logger = logging.getLogger(__name__)

MONEY = "decimal(12,2)"
PRICE_KEY = ("price_date", "zone", "commodity", "unit")

WEIGHT = {"kg": "1", "g": "0.001"}
VOLUME = {"l": "1", "ml": "0.001"}
OIL = {"l": "0.92", "ml": "0.00092"}  # oil is sold by the litre, priced by the kg: 0.92 kg/l
# (pattern in the item name, commodity in the price data, pack unit -> market units)
MATCHES = (
    (r"\btoned milk\b", "Milk (pasteurized)", VOLUME),
    (r"\bwheat atta\b", "Wheat flour", WEIGHT),
    (r"\bonions?\b", "Onions", WEIGHT),
    (r"\bpotato(es)?\b", "Potatoes", WEIGHT),
    (r"\bsunflower oil\b", "Oil (sunflower)", OIL),
    (r"\btea\b", "Tea (black)", WEIGHT),
)
PACK_SIZE = r"(\d+(?:\.\d+)?)\s*(kg|g|ml|l)\b"  # "500 ml" in "Toned milk 500 ml"


def read_prices(spark: SparkSession, landing_dir: str) -> DataFrame | None:
    """Bronze: the landed price CSV, or None if no price file has been landed yet."""
    path = f"{landing_dir.rstrip('/')}/prices/*.csv"
    try:
        df = spark.read.option("header", True).csv(path)
    except AnalysisException as error:
        if error.getCondition() != "PATH_NOT_FOUND":
            raise
        logger.info("no price files in %s, skipping market prices", path)
        return None
    return df.withColumn("_source_file", F.col("_metadata.file_name")).withColumn(
        "_loaded_at", F.current_timestamp()
    )


def clean_prices(bronze: DataFrame) -> tuple[DataFrame, DataFrame]:
    """Silver: (retail prices in rupees, rejected retail rows with a reason)."""
    retail = bronze.filter((F.col("pricetype") == "Retail") & (F.col("currency") == "INR")).select(
        F.col("date").try_cast("date").alias("price_date"),
        F.col("market").alias("zone"),
        "category",
        "commodity",
        "unit",
        F.col("price").try_cast(MONEY).alias("price"),
        F.col("date").alias("raw_date"),
        F.col("price").alias("raw_price"),
        "_source_file",
        "_loaded_at",
    )
    reason = F.when(F.col("price_date").isNull(), F.lit("unreadable date")).when(
        F.col("price").isNull() | (F.col("price") <= 0), F.lit("missing or zero price")
    )
    checked = retail.withColumn("reason", reason)
    good = checked.filter(F.col("reason").isNull()).drop("reason", "raw_date", "raw_price")
    rejected = checked.filter(F.col("reason").isNotNull()).drop("price_date", "price")
    return good, rejected


def grocery_quantities(orders: DataFrame, lines: DataFrame) -> DataFrame:
    """Grocery lines that match a commodity, with the quantity in the market's unit."""
    matches = lines.sparkSession.createDataFrame(
        [
            (pattern, commodity, pack_unit, Decimal(factor))
            for pattern, commodity, factors in MATCHES
            for pack_unit, factor in factors.items()
        ],
        "pattern string, commodity string, pack_unit string, factor decimal(9,6)",
    )
    name = F.lower("item_name")
    groceries = (
        lines.drop("order_date")
        .join(orders.filter(F.col("channel").isin("grocery_app", "store")), "event_id")
        .select(
            "user_id",
            F.date_format("order_date", "yyyy-MM").alias("month"),
            name.alias("name"),
            F.regexp_extract(name, PACK_SIZE, 1).try_cast("decimal(9,3)").alias("pack_size"),
            F.regexp_extract(name, PACK_SIZE, 2).alias("line_unit"),
            "quantity",
            "line_total",
        )
    )
    return groceries.join(
        F.broadcast(matches), F.expr("line_unit = pack_unit AND name RLIKE pattern")
    ).withColumn(
        "market_quantity",
        (F.col("quantity") * F.col("pack_size") * F.col("factor")).cast("decimal(12,3)"),
    )


def price_comparison(orders: DataFrame, lines: DataFrame, prices: DataFrame) -> DataFrame:
    """Gold: what a household paid per kg or litre, next to the average of the zones.

    A month without published prices yet uses the latest earlier month; market_month says
    which one, so a report can show how fresh the comparison is.
    """
    paid = (
        grocery_quantities(orders, lines)
        .groupBy("user_id", "month", "commodity")
        .agg(F.sum("market_quantity").alias("quantity"), F.sum("line_total").alias("spent"))
        .filter(F.col("quantity") > 0)
    )
    market = prices.groupBy(
        F.date_format("price_date", "yyyy-MM").alias("market_month"), "commodity", "unit"
    ).agg(F.avg("price").cast(MONEY).alias("market_price"))
    latest_first = Window.partitionBy("user_id", "month", "commodity").orderBy(
        F.col("market_month").desc()
    )
    paid_per_unit = (F.col("spent") / F.col("quantity")).cast(MONEY)
    return (
        paid.join(market, "commodity")
        .filter(F.col("market_month") <= F.col("month"))
        .withColumn("_rank", F.row_number().over(latest_first))
        .filter(F.col("_rank") == 1)
        .select(
            "user_id",
            "month",
            "commodity",
            "unit",
            "quantity",
            "spent",
            paid_per_unit.alias("paid_per_unit"),
            "market_price",
            "market_month",
            ((paid_per_unit / F.col("market_price") - 1) * 100)
            .cast("decimal(7,1)")
            .alias("difference_pct"),
            (F.col("spent") - F.col("quantity") * F.col("market_price"))
            .cast(MONEY)
            .alias("above_market"),
        )
    )
