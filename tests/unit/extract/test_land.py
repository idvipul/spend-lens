"""Receipts become events only when they add up, and no file is read or counted twice."""

import json
from decimal import Decimal

import pytest

from spendlens.contracts import EventEnvelope
from spendlens.extract.land import land_receipts
from spendlens.extract.sample import write_sample


@pytest.fixture
def land(tmp_path, client):
    def run(*files, user="me"):
        return land_receipts(
            client,
            list(files),
            user_id=user,
            landing_dir=tmp_path / "landing",
            quarantine_dir=tmp_path / "quarantine",
        )

    return run


def _only_file(folder):
    (path,) = folder.rglob("*.jsonl")
    return path


def test_a_receipt_that_adds_up_lands_as_an_event(tmp_path, claude, land, reading):
    claude.reply(reading)
    result = land(write_sample(tmp_path / "receipt.pdf"))

    assert (result.landed, result.quarantined) == (1, 0)
    event = EventEnvelope.model_validate_json(_only_file(tmp_path / "landing").read_text())
    order = event.order()
    assert (order.merchant, order.total) == ("Green Basket Stores", Decimal("330.00"))
    assert order.item_total == Decimal("345.00")
    assert (event.source, event.user_id) == ("receipts", "me")
    assert event.event_time.date() == order.order_date


def test_the_request_holds_the_file_and_the_strict_schema(tmp_path, claude, land, reading):
    claude.reply(reading)
    land(write_sample(tmp_path / "receipt.pdf"))

    (request,) = claude.requests
    document, prompt = request["messages"][0]["content"]
    assert document["type"] == "document"
    assert document["source"]["media_type"] == "application/pdf"
    assert "never guess" in prompt["text"]
    schema = request["output_config"]["format"]["schema"]
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(reading)


def test_the_same_file_is_read_and_paid_for_once(tmp_path, claude, land, reading):
    path = write_sample(tmp_path / "receipt.pdf")
    copy = write_sample(tmp_path / "copy.pdf")
    claude.reply(reading)
    assert land(path, copy).skipped == 1
    assert land(path).skipped == 1
    assert len(claude.requests) == 1


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"total": "380.00"}, "total 380.00 != items"),
        ({"total": None}, "no total on the receipt"),
        ({"purchase_date": None}, "no purchase_date on the receipt"),
        ({"currency": "USD"}, "currency: Input should be 'INR'"),
        ({"lines": []}, "lines: List should have at least 1 item"),
    ],
)
def test_a_doubtful_receipt_is_quarantined_with_the_reason(
    tmp_path, claude, land, reading, change, reason
):
    claude.reply(reading | change)
    result = land(write_sample(tmp_path / "receipt.pdf"))

    assert (result.landed, result.quarantined) == (0, 1)
    assert not (tmp_path / "landing").exists()
    bad = json.loads(_only_file(tmp_path / "quarantine").read_text())
    assert bad["file"] == "receipt.pdf"
    assert reason in bad["reason"]


def test_missing_quantity_and_unit_price_are_worked_out(tmp_path, claude, land, reading):
    for line in reading["lines"]:
        line["unit_price"] = None
    reading["lines"][2]["quantity"] = None
    claude.reply(reading)
    assert land(write_sample(tmp_path / "receipt.pdf")).landed == 1


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_an_unusable_answer_is_quarantined(tmp_path, claude, land, reading, stop_reason):
    claude.reply(json.dumps(reading)[:80], stop_reason=stop_reason)
    assert land(write_sample(tmp_path / "receipt.pdf")).quarantined == 1


def test_a_second_try_that_works_clears_the_quarantine(tmp_path, claude, land, reading):
    path = write_sample(tmp_path / "receipt.pdf")
    claude.reply(reading | {"total": "1.00"})
    claude.reply(reading)
    assert land(path).quarantined == 1
    assert land(path).landed == 1
    assert not list((tmp_path / "quarantine").rglob("*.jsonl"))


def test_an_api_problem_is_not_blamed_on_the_receipt(tmp_path, claude, land):
    claude.reply("credit balance is too low", status=400)
    result = land(write_sample(tmp_path / "receipt.pdf"))
    assert (result.failed, result.quarantined) == (1, 0)
    assert not (tmp_path / "quarantine").exists()


def test_unsupported_files_never_reach_the_api(tmp_path, claude, land):
    photo = tmp_path / "photo.heic"
    photo.write_bytes(b"x")
    assert land(photo).reasons == {"photo.heic": "unsupported file type .heic"}
    assert claude.requests == []


def test_a_tax_invoice_line_counts_the_amount_paid(tmp_path, claude, land, reading):
    """GST invoices print a rate before tax beside an amount that includes the tax."""
    reading["lines"][0] |= {"quantity": "1", "unit_price": "47.62", "line_total": "56.00"}
    claude.reply(reading)
    assert land(write_sample(tmp_path / "receipt.pdf")).landed == 1
    event = EventEnvelope.model_validate_json(_only_file(tmp_path / "landing").read_text())
    first = event.order().lines[0]
    assert (first.unit_price, first.line_total) == (Decimal("56.00"), Decimal("56.00"))


def test_a_misread_line_amount_is_still_caught_by_the_total(tmp_path, claude, land, reading):
    reading["lines"][0]["line_total"] = "65.00"
    claude.reply(reading)
    assert land(write_sample(tmp_path / "receipt.pdf")).quarantined == 1
