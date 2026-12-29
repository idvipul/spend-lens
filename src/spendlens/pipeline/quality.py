"""Data quality checks that run after every pipeline run, locally and on Databricks.

Each check looks at the finished tables and records one row in ops.quality_checks:
what was checked, what was found, what was expected, and whether it passed. A failed
"error" check stops the run with DataQualityError, so a Databricks job is marked failed
and its failure email goes out. A failed "warn" check is only recorded and logged.

  orders have one row per event_id                  error
  orders have a user, a date and a total            error
  every order line belongs to an order              error
  gold monthly spend adds up to the silver orders   error
  quarantined share of bronze is at most 5%         warn

And once market prices are loaded:

  market prices have one row per month, zone and commodity   error
  the newest market price is at most 120 days old             warn

And once products are loaded:

  gold category spend adds up to the grocery lines           error
  at least 80% of grocery spend has a category               warn
"""

import logging
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from decimal import Decimal

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from spendlens.pipeline.lake import Lake
from spendlens.pipeline.prices import PRICE_KEY
from spendlens.pipeline.products import NOT_MATCHED, grocery_lines

logger = logging.getLogger(__name__)

CHECKS_TABLE = "ops.quality_checks"


class DataQualityError(RuntimeError):
    """One or more error-level checks failed."""


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    observed: str
    expected: str
    severity: str  # "error" stops the run, "warn" is only recorded


def _total(df, column: str) -> Decimal:
    return df.agg(F.sum(column)).first()[0] or Decimal("0")


def run_checks(
    spark: SparkSession, lake: Lake, bronze: str, max_quarantine_share: float = 0.05
) -> list[CheckResult]:
    """Check the silver and gold tables built from one bronze table."""
    orders = lake.read(spark, "silver.orders")
    rows = orders.count()
    duplicates = rows - orders.select("event_id").distinct().count()
    missing = orders.filter(
        F.col("user_id").isNull() | F.col("order_date").isNull() | F.col("total").isNull()
    ).count()
    orphans = lake.read(spark, "silver.order_lines").join(orders, "event_id", "left_anti").count()
    silver_total = _total(orders, "total")
    gold_total = _total(lake.read(spark, "gold.monthly_spend"), "total")
    bronze_rows = lake.count(spark, bronze)
    share = lake.count(spark, "silver.quarantine") / bronze_rows if bronze_rows else 0.0

    return [
        CheckResult(
            "orders have one row per event_id",
            duplicates == 0,
            f"{duplicates} duplicates",
            "0 duplicates",
            "error",
        ),
        CheckResult(
            "orders have a user, a date and a total",
            missing == 0,
            f"{missing} rows missing one",
            "0 rows",
            "error",
        ),
        CheckResult(
            "every order line belongs to an order",
            orphans == 0,
            f"{orphans} lines without an order",
            "0 lines",
            "error",
        ),
        CheckResult(
            "gold monthly spend adds up to the silver orders",
            gold_total == silver_total,
            f"gold {gold_total}, silver {silver_total}",
            "equal",
            "error",
        ),
        CheckResult(
            f"quarantined share of {bronze} is at most {max_quarantine_share:.0%}",
            share <= max_quarantine_share,
            f"{share:.1%}",
            f"at most {max_quarantine_share:.0%}",
            "warn",
        ),
    ]


def price_checks(
    spark: SparkSession, lake: Lake, today: date | None = None, max_age_days: int = 120
) -> list[CheckResult]:
    """Check the market prices: no double counting, and a source that is still updated."""
    prices = lake.read(spark, "silver.market_prices")
    duplicates = prices.count() - prices.select(*PRICE_KEY).distinct().count()
    newest = prices.agg(F.max("price_date")).first()[0]
    age = ((today or datetime.now(UTC).date()) - newest).days if newest else None
    return [
        CheckResult(
            "market prices have one row per month, zone and commodity",
            duplicates == 0,
            f"{duplicates} duplicates",
            "0 duplicates",
            "error",
        ),
        CheckResult(
            f"the newest market price is at most {max_age_days} days old",
            age is not None and age <= max_age_days,
            "no prices" if age is None else f"{age} days",
            f"at most {max_age_days} days",
            "warn",
        ),
    ]


def product_checks(
    spark: SparkSession, lake: Lake, min_matched_share: float = 0.8
) -> list[CheckResult]:
    """Check the category spend: no line lost or counted twice, and most of it matched."""
    lines = grocery_lines(lake.read(spark, "silver.orders"), lake.read(spark, "silver.order_lines"))
    spend = lake.read(spark, "gold.category_spend")
    silver_total, gold_total = _total(lines, "line_total"), _total(spend, "spent")
    matched = _total(spend.filter(F.col("category") != NOT_MATCHED), "spent")
    share = float(matched / gold_total) if gold_total else 1.0
    return [
        CheckResult(
            "gold category spend adds up to the grocery lines",
            gold_total == silver_total,
            f"gold {gold_total}, silver {silver_total}",
            "equal",
            "error",
        ),
        CheckResult(
            f"at least {min_matched_share:.0%} of grocery spend has a category",
            share >= min_matched_share,
            f"{share:.1%}",
            f"at least {min_matched_share:.0%}",
            "warn",
        ),
    ]


def record_checks(spark: SparkSession, lake: Lake, results: list[CheckResult]) -> None:
    """Append this run's results to ops.quality_checks, so the history can be queried."""
    checked_at = datetime.now(UTC)
    rows = [{**asdict(r), "checked_at": checked_at} for r in results]
    lake.append(spark.createDataFrame(rows), CHECKS_TABLE)


def enforce(results: list[CheckResult]) -> None:
    """Log every failed check; raise DataQualityError if any error-level check failed."""
    for r in results:
        if not r.passed:
            logger.warning(
                "check failed: %s (found %s, expected %s)",
                r.name,
                r.observed,
                r.expected,
                extra={"check": r.name, "severity": r.severity},
            )
    errors = [r.name for r in results if not r.passed and r.severity == "error"]
    if errors:
        raise DataQualityError("data quality checks failed: " + "; ".join(errors))
