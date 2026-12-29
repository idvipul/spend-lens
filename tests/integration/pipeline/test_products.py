"""Matching grocery names to products, with a small made-up catalogue (no real brands)."""

import csv
import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from spendlens.contracts import EventEnvelope, PurchaseOrder
from spendlens.pipeline.lake import PathLake
from spendlens.pipeline.products import clean_products, match_items
from spendlens.pipeline.run import run_pipeline

pytestmark = [pytest.mark.integration, pytest.mark.spark]

COLUMNS = ["code", "product_name", "brands", "quantity", "categories_tags"]
PRODUCTS = [
    ("01", "Toned Milk", "Sunrise", "500 ml", "en:dairies,en:milks"),
    ("02", "Toned Milk", "sunrise", "1 l", "en:dairies,en:milks"),
    ("03", "Toned Milk", "Sunrise, Sunrise Foods", "200ml", "en:dairies,en:milks"),
    ("04", "Cream & Onion Potato Chips", "Crunchy's", "52 g", "en:snacks,en:crisps"),
    ("05", "Onion", "Crunchy's", "30 g", "en:snacks,en:crisps"),
    ("06", "Egg Noodles", "Golden Bowl", "350 gm", "en:noodles"),
    ("07", "Brown Eggs", "Happy Hen", "6 pcs", "en:eggs"),
    ("08", "Brown Bread", "Oven Joy", "400g", "en:breads"),
    ("09", "", "Nameless", "1 kg", "en:snacks"),
    ("08", "Brown Bread", "Oven Joy", "400g", "en:breads"),
    ("10", "Buttermilk", "milk", "200 ml", "en:dairies"),
]


@pytest.fixture(scope="module")
def matched(spark):
    products = clean_products(spark.createDataFrame(PRODUCTS, COLUMNS)).cache()
    names = [
        ("Toned milk 500 ml",),
        ("SUNRISE Toned Milk 1 L",),
        ("Crunchy's Cream & Onion Potato Chips 52g",),
        ("Onions 1 kg",),
        ("Eggs 6 pcs",),
        ("Brown bread 400 g",),
        ("Dishwash liquid 500 ml",),
    ]
    rows = match_items(spark.createDataFrame(names, ["item_name"]), products).collect()
    return products, {row.item_name: row for row in rows}


def test_products_are_cleaned(matched):
    products, _ = matched
    rows = {row.code: row for row in products.collect()}
    assert len(rows) == 9  # the nameless one and the repeated code are gone
    assert {rows[c].brand for c in ("01", "02", "03")} == {"Sunrise"}
    assert rows["10"].brand is None  # "milk" is a kind of food, not a brand
    assert (rows["02"].pack_size, rows["02"].pack_unit) == (Decimal("1000.0"), "ml")
    assert (rows["06"].pack_size, rows["06"].pack_unit) == (Decimal("350.0"), "g")
    assert rows["04"].category == "Snacks and sweets"


def test_a_named_brand_matches_the_product_with_the_same_pack(matched):
    _, items = matched
    milk = items["SUNRISE Toned Milk 1 L"]
    assert (milk.match, milk.brand, milk.product_code) == ("product", "Sunrise", "02")
    chips = items["Crunchy's Cream & Onion Potato Chips 52g"]
    assert (chips.match, chips.product_code) == ("product", "04")


def test_without_a_brand_only_the_category_is_given(matched):
    _, items = matched
    milk = items["Toned milk 500 ml"]
    assert (milk.match, milk.category, milk.brand) == ("category", "Dairy", None)
    assert items["Brown bread 400 g"].category == "Bread"


def test_lookalikes_are_not_mixed_up(matched):
    _, items = matched
    assert items["Onions 1 kg"].category == "Fruit and vegetables"  # not crisps
    assert items["Eggs 6 pcs"].category == "Eggs"  # not egg noodles
    soap = items["Dishwash liquid 500 ml"]
    assert (soap.match, soap.category, soap.score) == ("none", "Not matched", None)


def test_category_spend_through_the_pipeline(tmp_path, spark, milk_order_data):
    orders, products = tmp_path / "landing" / "synthetic", tmp_path / "landing" / "products"
    orders.mkdir(parents=True)
    products.mkdir()
    order = json.loads(json.dumps(milk_order_data))
    order["lines"].append(
        {"name": "Dishwash liquid 500 ml", "quantity": "1", "unit_price": "9.00"}
        | {"line_total": "9.00"}
    )
    order["item_total"], order["total"] = "65.00", "119.00"
    event = EventEnvelope.for_order(
        PurchaseOrder.model_validate(order),
        source="synthetic",
        user_id="u_0001",
        event_time=datetime(2026, 11, 14, 4, 0, tzinfo=UTC),
        ingested_at=datetime(2026, 11, 14, 5, 0, tzinfo=UTC),
    )
    (orders / "events-2026-11.jsonl").write_text(event.model_dump_json() + "\n")
    with (products / "products.csv").open("w", newline="") as file:
        csv.writer(file).writerows([COLUMNS, *PRODUCTS])

    counts = run_pipeline(spark, tmp_path / "landing", tmp_path / "lake")

    assert counts["bronze.products"] == 11 and counts["silver.products"] == 9
    lake = PathLake(tmp_path / "lake")
    spend = {r.category: r for r in lake.read(spark, "gold.category_spend").collect()}
    assert {c: r.spent for c, r in spend.items()} == {
        "Dairy": Decimal("56.00"),
        "Not matched": Decimal("9.00"),
    }
    assert spend["Dairy"].month == "2026-11"
    checks = lake.read(spark, "ops.quality_checks").filter("not passed")
    assert checks.count() == 0  # 56 of 65 rupees has a category, above 80%
