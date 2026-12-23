"""The event contract in the shape Spark reads it, kept next to the pydantic models.

Spark needs its own description of the JSON to parse it (a schema in DDL text).
Keeping it here, beside the contracts, means one place to change when a contract
changes, and a unit test fails if the two ever disagree.

Money and quantities are read as text and cast to exact decimals later, so nothing
passes through a float on the way in.
"""

ORDER_LINE = {
    "name": "STRING",
    "quantity": "STRING",
    "unit_price": "STRING",
    "line_total": "STRING",
}

FEE = {"type": "STRING", "amount": "STRING"}

PURCHASE_ORDER = {
    "order_id": "STRING",
    "merchant": "STRING",
    "channel": "STRING",
    "order_date": "DATE",
    "currency": "STRING",
    "lines": [ORDER_LINE],
    "fees": [FEE],
    "discount": "STRING",
    "taxes": "STRING",
    "round_off": "STRING",
    "item_total": "STRING",
    "total": "STRING",
}

EVENT_ENVELOPE = {
    "event_id": "STRING",
    "event_type": "STRING",
    "schema_version": "INT",
    "source": "STRING",
    "source_record_id": "STRING",
    "user_id": "STRING",
    "event_time": "TIMESTAMP",
    "ingested_at": "TIMESTAMP",
    "payload": PURCHASE_ORDER,
    "storage_uri": "STRING",
    "content_type": "STRING",
}


def _spark_type(value) -> str:
    if isinstance(value, dict):
        return "STRUCT<" + ", ".join(f"{k}: {_spark_type(v)}" for k, v in value.items()) + ">"
    if isinstance(value, list):
        return f"ARRAY<{_spark_type(value[0])}>"
    return value


def to_ddl(fields: dict) -> str:
    """Top-level DDL, like 'event_id STRING, payload STRUCT<order_id: STRING, ...>'."""
    return ", ".join(f"{name} {_spark_type(value)}" for name, value in fields.items())


EVENT_SCHEMA = to_ddl(EVENT_ENVELOPE)
