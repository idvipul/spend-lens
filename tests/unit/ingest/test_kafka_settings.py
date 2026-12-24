"""Kafka sign-in settings: none for local Kafka, SASL with a connection string for Event Hubs."""

from spendlens.ingest.kafka import client_settings

CONNECTION = (
    "Endpoint=sb://evhns-x.servicebus.windows.net/;SharedAccessKeyName=producer;SharedAccessKey=x"
)


def test_local_kafka_needs_no_sign_in():
    assert client_settings(None) == {}


def test_event_hubs_signs_in_with_the_connection_string():
    settings = client_settings(CONNECTION)
    assert settings["security_protocol"] == "SASL_SSL"
    assert settings["sasl_plain_username"] == "$ConnectionString"
    assert settings["sasl_plain_password"] == CONNECTION
