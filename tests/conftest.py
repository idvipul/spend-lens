"""Shared test data. pytest loads this file automatically."""

import pytest


@pytest.fixture
def milk_order() -> dict:
    """The QuickCart order from the README: 2 milk packets, 3 fees, total 110.00."""
    return {
        "order_id": "qc_1001",
        "merchant": "QuickCart",
        "channel": "grocery_app",
        "order_date": "2026-11-14",
        "lines": [
            {
                "name": "Toned milk 500 ml",
                "quantity": "2",
                "unit_price": "28.00",
                "line_total": "56.00",
            }
        ],
        "fees": [
            {"type": "delivery", "amount": "30.00"},
            {"type": "small_cart", "amount": "15.00"},
            {"type": "handling", "amount": "9.00"},
        ],
        "item_total": "56.00",
        "total": "110.00",
    }
