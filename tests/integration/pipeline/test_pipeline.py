"""The Spark pipeline on small, known data: bronze, silver and gold.

The landing file holds the README milk order twice (a duplicate), one order whose
total does not add up, one order with no taxes, one event from a future schema version,
and one line that is not JSON. The pipeline runs once for the whole module, and each
test checks one layer.
"""

import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pyspark.sql import functions as F

from spendlens.contracts import EventEnvelope, PurchaseOrder
from spendlens.pipeline.run import run_pipeline

pytestmark = [pytest.mark.integration, pytest.mark.spark]


def _event_line(order: dict, ingested_hour: int) -> str:
    event = EventEnvelope.for_order(
        PurchaseOrder.model_validate(order),
        source="synthetic",
        user_id="u_0001",
        event_time=datetime(2026, 11, 14, 4, 0, tzinfo=UTC),
        ingested_at=datetime(2026, 11, 14, ingested_hour, 0, tzinfo=UTC),
    )
    return event.model_dump_json()


@pytest.fixture(scope="module")
def lake(tmp_path_factory, spark, milk_order_data):
    root = tmp_path_factory.mktemp("pipeline")
    landing = root / "landing" / "synthetic"
    landing.mkdir(parents=True)

    bad_total = json.loads(_event_line({**milk_order_data, "order_id": "qc_1002"}, 5))
    bad_total["payload"]["total"] = "999.00"
    no_taxes = json.loads(_event_line({**milk_order_data, "order_id": "qc_1003"}, 5))
    del no_taxes["payload"]["taxes"]
    future_version = json.loads(_event_line({**milk_order_data, "order_id": "qc_1004"}, 5))
    future_version["schema_version"] = 2
    lines = [
        _event_line(milk_order_data, ingested_hour=5),
        _event_line(milk_order_data, ingested_hour=6),
        json.dumps(bad_total),
        json.dumps(no_taxes),
        json.dumps(future_version),
        "{not json",
    ]
    landing.joinpath("events-2026-11.jsonl").write_text("\n".join(lines) + "\n")

    counts = run_pipeline(spark, root / "landing", root / "lake")
    return root, counts


def _table(spark, lake_dir, name):
    return spark.read.format("delta").load(str(lake_dir / name))


def test_bronze_keeps_every_line(lake):
    _, counts = lake
    assert counts["bronze.events"] == 6


def test_silver_drops_the_duplicate_and_quarantines_bad_rows(spark, lake):
    root, counts = lake
    assert counts["silver.orders"] == 1
    assert counts["silver.order_lines"] == 1
    assert counts["silver.order_fees"] == 3

    quarantine = _table(spark, root / "lake", "silver/quarantine").collect()
    assert sorted(row.reason for row in quarantine) == [
        "missing amount",
        "total does not add up",
        "unreadable event",
        "unsupported schema version",
    ]

    orders = _table(spark, root / "lake", "silver/orders")
    order = orders.first()
    assert order.fees_total == Decimal("54.00")
    assert order.total == Decimal("110.00")
    # Format in Spark (UTC session) rather than first(), which converts to local time.
    ingested = orders.select(F.date_format("ingested_at", "yyyy-MM-dd HH:mm")).first()[0]
    assert ingested == "2026-11-14 06:00"  # the latest copy wins


def test_every_bronze_line_is_accounted_for(lake):
    _, counts = lake
    duplicates = 1
    assert counts["bronze.events"] == (
        counts["silver.orders"] + counts["silver.quarantine"] + duplicates
    )


def test_gold_has_the_readme_numbers(spark, lake):
    root, _ = lake
    spend = _table(spark, root / "lake", "gold/monthly_spend").first()
    assert (spend.month, spend.merchant, spend.orders) == ("2026-11", "QuickCart", 1)
    assert (spend.items, spend.fees, spend.total) == (
        Decimal("56.00"),
        Decimal("54.00"),
        Decimal("110.00"),
    )

    fees = _table(spark, root / "lake", "gold/monthly_fees").collect()
    assert {row.fee_type: row.amount for row in fees} == {
        "delivery": Decimal("30.00"),
        "small_cart": Decimal("15.00"),
        "handling": Decimal("9.00"),
    }


def test_running_twice_gives_the_same_tables(spark, lake):
    root, first = lake
    assert run_pipeline(spark, root / "landing", root / "lake") == first


def test_every_run_records_its_quality_checks(spark, lake):
    root, _ = lake
    checks = _table(spark, root / "lake", "ops/quality_checks")
    errors = checks.filter("severity = 'error'")
    assert errors.count() >= 4 and errors.filter("not passed").count() == 0
    # 4 of the 6 bronze lines are quarantined on purpose, so the warning is recorded.
    assert checks.filter("severity = 'warn' and not passed").count() >= 1
