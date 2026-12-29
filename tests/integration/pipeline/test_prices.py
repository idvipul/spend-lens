"""Market prices through the whole pipeline, next to one known grocery order.

Two 500 ml milk packets for 56.00 is 1 litre at 56.00. The October average of the two
zones is 50.00, so the household paid 12% more. November prices aren't published yet,
so the November order is compared with October.
"""

import csv
import json
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from spendlens.contracts import EventEnvelope, PurchaseOrder
from spendlens.pipeline.lake import PathLake
from spendlens.pipeline.prices import grocery_quantities
from spendlens.pipeline.quality import price_checks
from spendlens.pipeline.run import run_pipeline

pytestmark = [pytest.mark.integration, pytest.mark.spark]

COLUMNS = ["date", "market", "category", "commodity", "unit", "pricetype", "currency", "price"]
PRICES = [
    ("2026-09-15", "North Zone", "Milk (pasteurized)", "L", "Retail", "40.00"),
    ("2026-10-15", "North Zone", "Milk (pasteurized)", "L", "Retail", "48.00"),
    ("2026-10-15", "South Zone", "Milk (pasteurized)", "L", "Retail", "52.00"),
    ("2026-10-15", "South Zone", "Milk (pasteurized)", "L", "Wholesale", "10.00"),
    ("2026-12-15", "North Zone", "Milk (pasteurized)", "L", "Retail", "99.00"),
    ("2026-10-15", "East Zone", "Milk (pasteurized)", "L", "Retail", ""),
    ("not a date", "East Zone", "Milk (pasteurized)", "L", "Retail", "50.00"),
]


@pytest.fixture(scope="module")
def built(tmp_path_factory, spark, milk_order_data):
    root = tmp_path_factory.mktemp("prices")
    orders, prices = root / "landing" / "synthetic", root / "landing" / "prices"
    orders.mkdir(parents=True)
    prices.mkdir()
    # A second item with no matching commodity must not appear in the comparison.
    order = json.loads(json.dumps(milk_order_data))
    order["lines"].append(
        {"name": "Eggs 6 pcs", "quantity": "1", "unit_price": "48.00", "line_total": "48.00"}
    )
    order["item_total"], order["total"] = "104.00", "158.00"
    event = EventEnvelope.for_order(
        PurchaseOrder.model_validate(order),
        source="synthetic",
        user_id="u_0001",
        event_time=datetime(2026, 11, 14, 4, 0, tzinfo=UTC),
        ingested_at=datetime(2026, 11, 14, 5, 0, tzinfo=UTC),
    )
    (orders / "events-2026-11.jsonl").write_text(event.model_dump_json() + "\n")
    with (prices / "prices.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        for day, zone, commodity, unit, kind, price in PRICES:
            writer.writerow([day, zone, "milk and dairy", commodity, unit, kind, "INR", price])
    return PathLake(root / "lake"), run_pipeline(spark, root / "landing", root / "lake")


def test_bad_prices_are_quarantined_with_a_reason(spark, built):
    lake, counts = built
    assert counts["bronze.market_prices"] == 7
    assert counts["silver.market_prices"] == 4  # the wholesale row is not a retail price
    rejected = lake.read(spark, "silver.market_prices_quarantine").collect()
    assert sorted(row.reason for row in rejected) == ["missing or zero price", "unreadable date"]


def test_price_paid_is_compared_with_the_latest_published_month(spark, built):
    lake, counts = built
    assert counts["gold.price_comparison"] == 1
    row = lake.read(spark, "gold.price_comparison").first()
    assert (row.user_id, row.month, row.commodity) == ("u_0001", "2026-11", "Milk (pasteurized)")
    assert (row.quantity, row.spent) == (Decimal("1.000"), Decimal("56.00"))
    assert (row.paid_per_unit, row.market_price) == (Decimal("56.00"), Decimal("50.00"))
    assert row.market_month == "2026-10"
    assert (row.difference_pct, row.above_market) == (Decimal("12.0"), Decimal("6.00"))


def test_old_prices_give_a_warning(spark, built):
    lake, _ = built
    fresh = price_checks(spark, lake, today=date(2027, 1, 1))
    stale = price_checks(spark, lake, today=date(2027, 12, 1))
    assert [r.passed for r in fresh] == [True, True]
    assert [(r.passed, r.severity) for r in stale] == [(True, "error"), (False, "warn")]


def test_shop_receipts_are_compared_but_restaurant_orders_are_not(spark):
    day = date(2026, 12, 5)
    orders = spark.createDataFrame(
        [("e1", "me", "store", day), ("e2", "me", "food_delivery", day)],
        ["event_id", "user_id", "channel", "order_date"],
    )
    lines = spark.createDataFrame(
        [
            (event_id, "Toned milk 500 ml", Decimal("2.000"), Decimal("56.00"), day)
            for event_id in ("e1", "e2")
        ],
        "event_id string, item_name string, quantity decimal(12,3), "
        "line_total decimal(12,2), order_date date",
    )
    (row,) = grocery_quantities(orders, lines).collect()
    assert (row.market_quantity, row.line_total) == (Decimal("1.000"), Decimal("56.00"))
