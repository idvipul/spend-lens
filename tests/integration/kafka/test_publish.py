"""Publishing landed events to local Kafka, and registering their schema."""

from pathlib import Path

import pytest
from kafka import KafkaConsumer

from spendlens.ingest.kafka import SCHEMA_REGISTRY, publish_events, register_schema

pytestmark = [pytest.mark.integration, pytest.mark.kafka]

SCHEMA = Path("schemas/event_envelope.v1.json")


def _land(tmp_path, lines):
    landing = tmp_path / "landing" / "synthetic"
    landing.mkdir(parents=True)
    landing.joinpath("events-2026-11.jsonl").write_text("\n".join(lines) + "\n")
    return tmp_path / "landing"


def test_every_landed_event_reaches_the_topic(tmp_path, kafka_bootstrap, topic):
    lines = [
        '{"event_id": "evt_a", "n": 1}',
        '{"event_id": "evt_b", "n": 2}',
        '{"event_id": "evt_a", "n": 1}',
    ]
    sent = publish_events(_land(tmp_path, lines), bootstrap=kafka_bootstrap, topic=topic)
    assert sent == 3

    consumer = KafkaConsumer(
        topic,
        bootstrap_servers=kafka_bootstrap,
        auto_offset_reset="earliest",
        consumer_timeout_ms=5000,
    )
    messages = list(consumer)
    consumer.close()
    assert sorted(m.key for m in messages) == [b"evt_a", b"evt_a", b"evt_b"]
    # Same key, same partition: both copies of evt_a sit together for deduplication.
    assert len({m.partition for m in messages if m.key == b"evt_a"}) == 1


def test_registering_the_same_schema_twice_gives_the_same_id(kafka_bootstrap, topic):
    first = register_schema(SCHEMA, registry=SCHEMA_REGISTRY, topic=topic)
    assert register_schema(SCHEMA, registry=SCHEMA_REGISTRY, topic=topic) == first
