"""Quality checks: clean tables pass, a duplicated order fails and stops the run."""

from datetime import date
from decimal import Decimal

import pytest

from spendlens.pipeline.lake import PathLake
from spendlens.pipeline.quality import DataQualityError, enforce, record_checks, run_checks

pytestmark = [pytest.mark.integration, pytest.mark.spark]


def _lake(spark, root, order_ids, gold_total="110.00"):
    lake = PathLake(root)
    orders = [
        {
            "event_id": e,
            "user_id": "u_0001",
            "order_date": date(2026, 11, 14),
            "total": Decimal("110.00"),
        }
        for e in order_ids
    ]
    lake.overwrite(
        spark.createDataFrame(
            orders, "event_id string, user_id string, order_date date, total decimal(12,2)"
        ),
        "silver.orders",
    )
    lake.overwrite(spark.createDataFrame([{"event_id": order_ids[0]}]), "silver.order_lines")
    lake.overwrite(spark.createDataFrame([{"raw": "x"}]).limit(0), "silver.quarantine")
    lake.overwrite(spark.createDataFrame([{"raw": "x"}] * len(order_ids)), "bronze.events")
    gold = spark.createDataFrame(
        [{"total": Decimal(gold_total) * len(order_ids)}], "total decimal(22,2)"
    )
    lake.overwrite(gold, "gold.monthly_spend")
    return lake


def test_clean_tables_pass(spark, tmp_path):
    lake = _lake(spark, tmp_path, ["e1", "e2"])
    results = run_checks(spark, lake, "bronze.events")
    assert all(r.passed for r in results)
    enforce(results)  # does not raise


def test_a_duplicate_order_fails_and_stops_the_run(spark, tmp_path):
    lake = _lake(spark, tmp_path, ["e1", "e1"])
    results = run_checks(spark, lake, "bronze.events")
    failed = [r.name for r in results if not r.passed]
    assert failed == ["orders have one row per event_id"]
    with pytest.raises(DataQualityError, match="one row per event_id"):
        enforce(results)


def test_results_are_kept_run_after_run(spark, tmp_path):
    lake = _lake(spark, tmp_path, ["e1"])
    for _ in range(2):
        record_checks(spark, lake, run_checks(spark, lake, "bronze.events"))
    assert lake.read(spark, "ops.quality_checks").count() == 10
