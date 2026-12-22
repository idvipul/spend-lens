"""Shared test data. pytest loads this file automatically."""

import copy

import pytest


@pytest.fixture(scope="session")
def milk_order_data() -> dict:
    """The QuickCart order from the README: 2 milk packets, 3 fees, total 110.00.

    Session scoped so slow, shared fixtures (like the Spark lake) can use it.
    Tests should take `milk_order` instead, which is a fresh copy each time.
    """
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


@pytest.fixture
def milk_order(milk_order_data) -> dict:
    """A fresh copy of the README order"""
    return copy.deepcopy(milk_order_data)
