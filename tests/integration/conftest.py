"""Shared fixtures for integration tests."""

import pytest


@pytest.fixture(scope="session")
def spark(tmp_path_factory):
    """One local Spark session for every Spark test, because starting Spark takes seconds.

    Skipped, not failed, when the spark extra is not installed.
    """
    pytest.importorskip("pyspark", reason="install the spark extra: pip install -e '.[dev,spark]'")
    from spendlens.pipeline.spark import local_spark

    session = local_spark("spendlens-tests", str(tmp_path_factory.mktemp("warehouse")))
    yield session
    session.stop()
