"""Spark's Event Hubs settings use Databricks' renamed Kafka classes unless told otherwise."""

import pytest

pytest.importorskip("pyspark")

from spendlens.pipeline.stream import event_hubs_options  # noqa: E402

CONNECTION = (
    "Endpoint=sb://evhns-x.servicebus.windows.net/;SharedAccessKeyName=consumer;SharedAccessKey=x"
)


def test_databricks_uses_the_shaded_login_class():
    login = event_hubs_options(CONNECTION)["kafka.sasl.jaas.config"]
    assert login.startswith("kafkashaded.org.apache.kafka.common.security.plain.PlainLoginModule")
    assert f'password="{CONNECTION}";' in login


def test_plain_spark_uses_the_normal_login_class():
    login = event_hubs_options(CONNECTION, shaded=False)["kafka.sasl.jaas.config"]
    assert login.startswith("org.apache.kafka.common.security.plain.PlainLoginModule")
