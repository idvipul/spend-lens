"""The Spark schema must list exactly the fields the pydantic contracts have."""

import pytest

from spendlens.contracts import EventEnvelope, Fee, OrderLine, PurchaseOrder
from spendlens.contracts.spark import (
    EVENT_ENVELOPE,
    EVENT_SCHEMA,
    FEE,
    ORDER_LINE,
    PURCHASE_ORDER,
    to_ddl,
)


@pytest.mark.parametrize(
    ("spark_fields", "model"),
    [
        (EVENT_ENVELOPE, EventEnvelope),
        (PURCHASE_ORDER, PurchaseOrder),
        (ORDER_LINE, OrderLine),
        (FEE, Fee),
    ],
)
def test_spark_schema_matches_the_contract(spark_fields, model):
    assert list(spark_fields) == list(model.model_fields)


def test_ddl_nests_structs_and_arrays():
    assert to_ddl({"a": "INT", "b": {"c": "STRING"}, "d": [{"e": "DATE"}]}) == (
        "a INT, b STRUCT<c: STRING>, d ARRAY<STRUCT<e: DATE>>"
    )


def test_event_schema_starts_with_the_envelope_fields():
    assert EVENT_SCHEMA.startswith("event_id STRING, event_type STRING, schema_version INT")
