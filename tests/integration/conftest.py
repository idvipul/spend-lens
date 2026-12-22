"""Shared fixtures for integration tests."""

import socket
import uuid

import pytest


@pytest.fixture(scope="session")
def spark(tmp_path_factory):
    """One local Spark session for every Spark test, because starting Spark takes seconds.

    It includes the Kafka reader, so streaming tests can share it. Skipped, not failed,
    when the spark extra is not installed.
    """
    pytest.importorskip("pyspark", reason="install the spark extra: pip install -e '.[dev,spark]'")
    from spendlens.pipeline.spark import local_spark

    session = local_spark(
        "spendlens-tests", str(tmp_path_factory.mktemp("warehouse")), with_kafka=True
    )
    yield session
    session.stop()


@pytest.fixture(scope="session")
def kafka_bootstrap():
    """Local Kafka's address. Kafka tests are skipped when it isn't running (make up)."""
    from spendlens.ingest.kafka import BOOTSTRAP

    host, port = BOOTSTRAP.split(":")
    try:
        socket.create_connection((host, int(port)), timeout=2).close()
    except OSError:
        pytest.skip("local Kafka is not running; start it with: make up")
    return BOOTSTRAP


@pytest.fixture
def topic():
    """A fresh topic name per test, so tests never see each other's messages."""
    return f"test-{uuid.uuid4().hex[:8]}"
