import json
from decimal import Decimal
from pathlib import Path

from spendlens.contracts import EventEnvelope

SAMPLES = Path(__file__).resolve().parents[3] / "data" / "samples" / "events"


def test_every_sample_event_is_valid():
    files = sorted(SAMPLES.glob("*.json"))
    assert files, "no sample events found"
    for path in files:
        EventEnvelope.model_validate(json.loads(path.read_text()))


def test_sample_purchase_matches_the_readme():
    event = EventEnvelope.model_validate(json.loads((SAMPLES / "purchase_record.json").read_text()))
    order = event.order()
    assert order.merchant == "QuickCart"
    assert order.fees_total == Decimal("54.00")
    assert order.total == Decimal("110.00")
