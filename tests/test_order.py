from decimal import Decimal

import pytest
from pydantic import ValidationError

from spendlens.contracts import PurchaseOrder


def test_valid_order_adds_up(milk_order):
    order = PurchaseOrder.model_validate(milk_order)
    assert order.fees_total == Decimal("54.00")
    assert order.total == Decimal("110.00")


def test_wrong_total_is_rejected(milk_order):
    with pytest.raises(ValidationError, match="total"):
        PurchaseOrder.model_validate({**milk_order, "total": "100.00"})


def test_wrong_line_total_is_rejected(milk_order):
    bad_line = {**milk_order["lines"][0], "line_total": "50.00"}
    with pytest.raises(ValidationError, match="line_total"):
        PurchaseOrder.model_validate({**milk_order, "lines": [bad_line]})


def test_negative_fee_is_rejected(milk_order):
    fees = [{"type": "delivery", "amount": "-30.00"}]
    with pytest.raises(ValidationError):
        PurchaseOrder.model_validate({**milk_order, "fees": fees})


def test_unknown_field_is_rejected(milk_order):
    with pytest.raises(ValidationError):
        PurchaseOrder.model_validate({**milk_order, "coupon": "SAVE10"})


def test_money_is_written_as_text_in_json(milk_order):
    order = PurchaseOrder.model_validate(milk_order)
    assert order.model_dump(mode="json")["total"] == "110.00"


def test_taxes_and_round_off_are_part_of_the_total(milk_order):
    order = PurchaseOrder.model_validate(
        {**milk_order, "taxes": "5.60", "round_off": "0.40", "total": "116.00"}
    )
    assert order.total == Decimal("116.00")


def test_round_off_above_one_rupee_is_rejected(milk_order):
    with pytest.raises(ValidationError):
        PurchaseOrder.model_validate({**milk_order, "round_off": "5.00", "total": "115.00"})
