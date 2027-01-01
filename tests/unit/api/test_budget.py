"""How a monthly budget reads against this month's receipts."""

from datetime import date
from decimal import Decimal

import pytest

from spendlens.api.budget import budget_status, load_limit, remove_limit, save_limit
from spendlens.contracts import PurchaseOrder

JANUARY = date(2027, 1, 1)


def order(total: str, day: str) -> PurchaseOrder:
    return PurchaseOrder.model_validate(
        {
            "order_id": f"o_{day}_{total}",
            "merchant": "Green Basket Stores",
            "channel": "store",
            "order_date": day,
            "lines": [
                {"name": "Atta 1 kg", "quantity": "1", "unit_price": total, "line_total": total}
            ],
            "fees": [],
            "discount": "0",
            "taxes": "0",
            "item_total": total,
            "total": total,
        }
    )


def test_only_this_months_receipts_count():
    orders = [order("1000.00", "2027-01-05"), order("9000.00", "2026-12-20")]
    status = budget_status(orders, Decimal("5000"), JANUARY)
    assert status["spent"] == "1000.00"
    assert status["left"] == "4000.00"
    assert status["percent"] == 20
    assert status["state"] == "ok"


@pytest.mark.parametrize(
    ("spent", "state"),
    [("3999.00", "ok"), ("4000.00", "near"), ("5000.00", "near"), ("5000.01", "over")],
)
def test_near_from_80_percent_and_over_past_the_limit(spent, state):
    status = budget_status([order(spent, "2027-01-10")], Decimal("5000"), JANUARY)
    assert status["state"] == state


def test_over_says_by_how_much_and_nothing_is_left():
    status = budget_status([order("6200.00", "2027-01-10")], Decimal("5000"), JANUARY)
    assert status["over_by"] == "1200.00"
    assert status["left"] == "0.00"


def test_without_a_limit_only_the_spend_shows():
    status = budget_status([order("100.00", "2027-01-02")], None, JANUARY)
    assert status == {"month": "2027-01", "spent": "100.00", "monthly": None}


def test_a_limit_is_saved_and_removed(tmp_path):
    assert load_limit(tmp_path, "vipul") is None
    save_limit(tmp_path, "vipul", Decimal("15000.00"))
    assert load_limit(tmp_path, "vipul") == Decimal("15000.00")
    remove_limit(tmp_path, "vipul")
    assert load_limit(tmp_path, "vipul") is None
