import json
from datetime import UTC, datetime

from spendlens.contracts import EventEnvelope
from spendlens.ingest.land import land_file

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def _raw(milk_order: dict, **changes) -> str:
    return json.dumps(
        {**milk_order, "user_id": "u_0001", "ordered_at": "2026-11-14T09:30:00+05:30", **changes}
    )


def test_good_and_bad_records_are_split(tmp_path, milk_order):
    raw = tmp_path / "raw" / "raw-2026-11.jsonl"
    raw.parent.mkdir()
    raw.write_text(
        "\n".join(
            [
                _raw(milk_order),
                _raw(milk_order, order_id="qc_1002", total="160.00"),
                _raw(milk_order, order_id="qc_1003", merchant=""),
                "not json",
            ]
        )
        + "\n"
    )
    result = land_file(
        raw,
        source="synthetic",
        landing_dir=tmp_path / "landing",
        quarantine_dir=tmp_path / "quarantine",
        ingested_at=NOW,
    )
    assert (result.landed, result.quarantined) == (1, 3)

    landed = (tmp_path / "landing" / "synthetic" / "events-2026-11.jsonl").read_text()
    event = EventEnvelope.model_validate_json(landed.splitlines()[0])
    assert event.event_time == datetime(2026, 11, 14, 4, 0, tzinfo=UTC)
    assert event.order().total == 110

    quarantined = (tmp_path / "quarantine" / "synthetic" / "events-2026-11.jsonl").read_text()
    reasons = [json.loads(line)["reason"] for line in quarantined.splitlines()]
    assert any("total" in r for r in reasons)
    assert any(r.startswith("merchant") for r in reasons)
    assert any(r.startswith("JSONDecodeError") for r in reasons)
