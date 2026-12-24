"""Short table names map to Delta folders locally and to Unity Catalog on Databricks."""

from pathlib import Path

import pytest

pytest.importorskip("pyspark")

from spendlens.pipeline.lake import CatalogLake, PathLake, as_lake  # noqa: E402
from spendlens.pipeline.stream import event_hubs_options  # noqa: E402


def test_path_lake_puts_each_table_in_its_layer_folder(tmp_path):
    lake = PathLake(tmp_path)
    assert lake.path("bronze.events") == tmp_path / "bronze" / "events"
    assert lake.path("gold.monthly_spend") == tmp_path / "gold" / "monthly_spend"


def test_path_lake_sees_a_table_only_once_it_has_a_delta_log(tmp_path):
    lake = PathLake(tmp_path)
    assert not lake.exists(None, "silver.orders")
    (tmp_path / "silver" / "orders" / "_delta_log").mkdir(parents=True)
    assert lake.exists(None, "silver.orders")


def test_catalog_lake_prefixes_the_catalog():
    assert CatalogLake("spendlens").full_name("silver.orders") == "spendlens.silver.orders"


def test_as_lake_turns_a_folder_into_a_path_lake(tmp_path):
    assert as_lake(tmp_path) == PathLake(tmp_path)
    assert as_lake(str(tmp_path)) == PathLake(Path(tmp_path))
    catalog = CatalogLake("spendlens")
    assert as_lake(catalog) is catalog


@pytest.mark.parametrize(
    ("shaded", "module"),
    [(True, "kafkashaded.org.apache.kafka"), (False, "org.apache.kafka")],
)
def test_event_hubs_options_sign_in_with_the_connection_string(shaded, module):
    options = event_hubs_options("Endpoint=sb://x/;SharedAccessKey=k", shaded=shaded)
    assert options["kafka.security.protocol"] == "SASL_SSL"
    assert options["kafka.sasl.mechanism"] == "PLAIN"
    jaas = options["kafka.sasl.jaas.config"]
    assert jaas.startswith(f"{module}.common.security.plain.PlainLoginModule required ")
    assert 'password="Endpoint=sb://x/;SharedAccessKey=k";' in jaas
