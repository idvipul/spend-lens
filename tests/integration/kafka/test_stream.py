"""Kafka to bronze with Spark Structured Streaming, then silver and gold from it."""

from datetime import UTC, datetime

import pytest

from spendlens.contracts import EventEnvelope, PurchaseOrder
from spendlens.ingest.kafka import publish_events
from spendlens.pipeline.run import build_downstream
from spendlens.pipeline.stream import stream_to_bronze

pytestmark = [pytest.mark.integration, pytest.mark.kafka, pytest.mark.spark]


def _event(order: dict) -> str:
    return EventEnvelope.for_order(
        PurchaseOrder.model_validate(order),
        source="synthetic",
        user_id="u_0001",
        event_time=datetime(2026, 11, 14, 4, 0, tzinfo=UTC),
        ingested_at=datetime(2026, 11, 14, 5, 0, tzinfo=UTC),
    ).model_dump_json()


def _land(folder, lines):
    landing = folder / "synthetic"
    landing.mkdir(parents=True)
    landing.joinpath("events.jsonl").write_text("\n".join(lines) + "\n")
    return folder


def test_stream_reads_each_message_once(tmp_path, spark, kafka_bootstrap, topic, milk_order_data):
    milk = _event(milk_order_data)
    other = _event({**milk_order_data, "order_id": "qc_2002"})
    lake, checkpoint = tmp_path / "lake", tmp_path / "checkpoint"
    table = lake / "bronze" / "kafka_events"  # where PathLake keeps bronze.kafka_events

    def stream():
        return stream_to_bronze(
            spark,
            bootstrap=kafka_bootstrap,
            topic=topic,
            lake=lake,
            table="bronze.kafka_events",
            checkpoint=checkpoint,
        )

    # The milk order is sent twice: Kafka keeps both, bronze keeps both, silver keeps one.
    publish_events(_land(tmp_path / "first", [milk, milk]), bootstrap=kafka_bootstrap, topic=topic)
    assert stream() == 2
    assert stream() == 0  # the checkpoint remembers what was already read

    publish_events(_land(tmp_path / "second", [other]), bootstrap=kafka_bootstrap, topic=topic)
    assert stream() == 1

    counts = build_downstream(spark, "bronze.kafka_events", lake)
    assert counts["silver.orders"] == 2
    assert counts["silver.quarantine"] == 0

    sources = [r._source_file for r in spark.read.format("delta").load(str(table)).collect()]
    assert all(s.startswith(f"kafka://{topic}/") for s in sources)
