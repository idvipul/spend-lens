"""End to end on real files: generate sample purchases, then land them."""

import json

import pytest

from spendlens.cli import main
from spendlens.contracts import EventEnvelope

pytestmark = pytest.mark.integration


def test_generate_then_ingest(tmp_path, capsys):
    raw, landing, quarantine = tmp_path / "raw", tmp_path / "landing", tmp_path / "quarantine"
    assert main(["generate", "--users", "40", "--months", "2", "--out", str(raw)]) == 0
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

    raw_count = sum(len(p.read_text().splitlines()) for p in raw.glob("*.jsonl"))
    landed = [line for p in landing.rglob("*.jsonl") for line in p.read_text().splitlines()]
    bad = [
        json.loads(line) for p in quarantine.rglob("*.jsonl") for line in p.read_text().splitlines()
    ]

    assert len(landed) + len(bad) == raw_count
    assert bad, "the generator plants defects, so something must be quarantined"
    for line in landed:
        EventEnvelope.model_validate_json(line)
    assert "landed" in capsys.readouterr().out


def test_ingest_without_raw_files_fails(tmp_path):
    assert main(["ingest", "--raw", str(tmp_path / "empty")]) == 1
