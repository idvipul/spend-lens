from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from spendlens.contracts import EventEnvelope, EventType, PurchaseOrder, make_event_id

NOW = datetime(2026, 11, 14, 9, 30, tzinfo=UTC)


def test_event_id_is_stable_and_depends_on_source():
    assert make_event_id("synthetic", "qc_1001") == make_event_id("synthetic", "qc_1001")
    assert make_event_id("synthetic", "qc_1001") != make_event_id("upload", "qc_1001")


def test_for_order_builds_a_valid_event(milk_order):
    order = PurchaseOrder.model_validate(milk_order)
    event = EventEnvelope.for_order(
        order, source="synthetic", user_id="u_001", event_time=NOW, ingested_at=NOW
    )
    assert event.event_type is EventType.PURCHASE_RECORD
    assert event.order() == order


def test_record_without_payload_is_rejected():
    with pytest.raises(ValidationError, match="payload"):
        EventEnvelope(
            event_id=make_event_id("s", "r1"),
            event_type=EventType.PURCHASE_RECORD,
            source="s",
            source_record_id="r1",
            user_id="u_001",
            event_time=NOW,
            ingested_at=NOW,
        )


def test_tampered_event_id_is_rejected():
    with pytest.raises(ValidationError, match="event_id"):
        EventEnvelope(
            event_id=make_event_id("s", "other"),
            event_type=EventType.PURCHASE_DOCUMENT,
            source="s",
            source_record_id="r1",
            user_id="u_001",
            event_time=NOW,
            ingested_at=NOW,
            storage_uri="landing/docs/r1.pdf",
            content_type="application/pdf",
        )


def test_time_without_timezone_is_rejected(milk_order):
    order = PurchaseOrder.model_validate(milk_order)
    with pytest.raises(ValidationError):
        EventEnvelope.for_order(
            order,
            source="s",
            user_id="u_001",
            event_time=datetime(2026, 11, 14, 9, 30),
            ingested_at=NOW,
        )


def test_india_time_is_stored_as_utc(milk_order):
    ist = timezone(timedelta(hours=5, minutes=30))
    order = PurchaseOrder.model_validate(milk_order)
    event = EventEnvelope.for_order(
        order,
        source="s",
        user_id="u_001",
        event_time=datetime(2026, 11, 14, 9, 30, tzinfo=ist),
        ingested_at=NOW,
    )
    assert event.event_time == datetime(2026, 11, 14, 4, 0, tzinfo=UTC)
    assert event.event_time.tzinfo is UTC
