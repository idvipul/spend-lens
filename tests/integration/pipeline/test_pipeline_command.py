"""End to end through the CLI: generate, ingest, then build the lake."""

import pytest

import spendlens.pipeline.spark
from spendlens.cli import main

pytestmark = [pytest.mark.integration, pytest.mark.spark]


def test_generate_ingest_pipeline(tmp_path, spark, capsys, monkeypatch):
    # The command starts and stops its own Spark session. Here it reuses the test
    # session instead, and must not stop it, because other tests still need it.
    monkeypatch.setattr(spendlens.pipeline.spark, "local_spark", lambda *args, **kwargs: spark)
    monkeypatch.setattr(spark, "stop", lambda: None)

    raw, landing, lake = tmp_path / "raw", tmp_path / "landing", tmp_path / "lake"
    quarantine = tmp_path / "quarantine"
    assert main(["generate", "--users", "20", "--months", "1", "--out", str(raw)]) == 0
    assert (
        main(
            [
                "ingest",
                "--raw",
                str(raw),
                "--landing",
                str(landing),
                "--quarantine",
                str(quarantine),
            ]
        )
        == 0
    )
    capsys.readouterr()

    assert main(["pipeline", "--landing", str(landing), "--lake", str(lake)]) == 0

    out = capsys.readouterr().out
    assert "silver.orders" in out
    assert "gold.monthly_spend" in out
    for table in ["bronze/events", "silver/orders", "gold/monthly_spend", "gold/monthly_fees"]:
        assert (lake / table / "_delta_log").is_dir()

    assert main(["show", "gold.monthly_fees", "--lake", str(lake), "--limit", "3"]) == 0
    assert "fee_type" in capsys.readouterr().out


def test_show_without_a_table_fails(tmp_path):
    assert main(["show", "gold.monthly_spend", "--lake", str(tmp_path)]) == 1


def test_pipeline_without_landed_events_fails(tmp_path):
    assert main(["pipeline", "--landing", str(tmp_path / "empty")]) == 1
