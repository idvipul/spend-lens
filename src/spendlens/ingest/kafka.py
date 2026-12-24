"""Send landed events to Kafka, and register their contract in the schema registry.

Locally Kafka is Redpanda (make up). On Azure the same code talks to Event Hubs,
which speaks the Kafka protocol; only the address and sign-in settings change:

  SPENDLENS_KAFKA_BOOTSTRAP          <namespace>.servicebus.windows.net:9093
  SPENDLENS_KAFKA_CONNECTION_STRING  the producer connection string from Key Vault

Each message's key is the event_id. Kafka sends every message with the same key to
the same partition, so a resent event lands next to the first copy, and silver's
deduplication keeps one of them.
"""

import json
import logging
import os
import urllib.request
from collections.abc import Iterator
from pathlib import Path

from kafka import KafkaAdminClient, KafkaProducer
from kafka.admin import NewTopic
from kafka.errors import TopicAlreadyExistsError

logger = logging.getLogger(__name__)
# The Kafka client logs every connection step at INFO; keep only problems.
logging.getLogger("kafka").setLevel(logging.WARNING)

BOOTSTRAP = os.getenv("SPENDLENS_KAFKA_BOOTSTRAP", "localhost:19092")
SCHEMA_REGISTRY = os.getenv("SPENDLENS_SCHEMA_REGISTRY", "http://localhost:18081")
CONNECTION_STRING = os.getenv("SPENDLENS_KAFKA_CONNECTION_STRING")
TOPIC = "purchase-events"


def client_settings(connection_string: str | None) -> dict[str, str]:
    """Sign-in settings for the Kafka client: none for local Kafka, SASL for Event Hubs.

    Event Hubs takes the literal user name "$ConnectionString" and the connection
    string as the password, over TLS.
    """
    if not connection_string:
        return {}
    return {
        "security_protocol": "SASL_SSL",
        "sasl_mechanism": "PLAIN",
        "sasl_plain_username": "$ConnectionString",
        "sasl_plain_password": connection_string,
    }


def landed_events(landing_dir: Path) -> Iterator[str]:
    """Every landed event line, file by file in name order."""
    for path in sorted(landing_dir.glob("*/*.jsonl")):
        for line in path.read_text().splitlines():
            if line.strip():
                yield line


def ensure_topic(bootstrap: str, topic: str, partitions: int = 3) -> None:
    """Create the topic if it doesn't exist yet. Three partitions let three readers share it."""
    admin = KafkaAdminClient(bootstrap_servers=bootstrap)
    try:
        admin.create_topics([NewTopic(topic, num_partitions=partitions, replication_factor=1)])
        logger.info("created topic %s with %d partitions", topic, partitions)
    except TopicAlreadyExistsError:
        pass
    finally:
        admin.close()


def publish_events(
    landing_dir: Path,
    *,
    bootstrap: str = BOOTSTRAP,
    topic: str = TOPIC,
    connection_string: str | None = CONNECTION_STRING,
) -> int:
    """Send every landed event to Kafka and return how many were sent."""
    if not connection_string:
        ensure_topic(bootstrap, topic)  # on Event Hubs, Terraform creates the topic
    producer = KafkaProducer(
        bootstrap_servers=bootstrap,
        **client_settings(connection_string),
        acks="all",  # wait until Kafka has stored the message safely
        retries=5,
        linger_ms=20,  # send in small batches instead of one network call per message
    )
    sent = 0
    try:
        for line in landed_events(landing_dir):
            event_id = json.loads(line)["event_id"]
            producer.send(topic, key=event_id.encode(), value=line.encode())
            sent += 1
        producer.flush()
    finally:
        producer.close()
    logger.info("sent %d events to %s", sent, topic, extra={"topic": topic, "events": sent})
    return sent


def register_schema(
    schema_path: Path, *, registry: str = SCHEMA_REGISTRY, topic: str = TOPIC
) -> int:
    """Register the event JSON Schema for the topic's messages and return its id.

    The subject is '<topic>-value', the usual naming, so tools like Redpanda Console
    show the schema next to the topic. Registering the same schema again returns the
    same id, so this is safe to run on every deploy.
    """
    body = json.dumps({"schemaType": "JSON", "schema": schema_path.read_text()}).encode()
    request = urllib.request.Request(
        f"{registry}/subjects/{topic}-value/versions",
        data=body,
        headers={"Content-Type": "application/vnd.schemaregistry.v1+json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        schema_id = json.loads(response.read())["id"]
    logger.info("registered %s as schema id %d", schema_path.name, schema_id)
    return schema_id
