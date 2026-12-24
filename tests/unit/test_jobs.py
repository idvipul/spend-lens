"""The Databricks job entry points: their arguments, and that they use Unity Catalog."""

import pytest

from spendlens import jobs


def test_batch_needs_a_catalog_and_a_landing_folder():
    with pytest.raises(SystemExit):
        jobs.batch(["--catalog", "spendlens"])


def test_batch_runs_the_pipeline_on_unity_catalog(monkeypatch):
    pytest.importorskip("pyspark")
    from spendlens.pipeline import run
    from spendlens.pipeline.lake import CatalogLake

    calls = []
    monkeypatch.setattr(jobs, "_spark", lambda: "spark")
    monkeypatch.setattr(run, "run_pipeline", lambda *args: calls.append(args))

    jobs.batch(["--catalog", "spendlens", "--landing", "abfss://landing@st.dfs.core.windows.net"])

    assert calls == [("spark", "abfss://landing@st.dfs.core.windows.net", CatalogLake("spendlens"))]
