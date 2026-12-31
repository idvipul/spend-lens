"""Reports straight from one user's landed receipts, the same sums as the gold tables.

gold.monthly_spend groups by user, month, channel and merchant in Spark. One person has a
few hundred receipts at most, so the API adds them up in plain Python instead, and a new
receipt shows in the totals the moment it lands.
"""

import csv
import io
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from spendlens.contracts import Channel, EventEnvelope, PurchaseOrder
from spendlens.extract.land import SOURCE

ZERO = Decimal("0.00")
AMOUNTS = ("items", "fees", "taxes", "discounts", "total")
CSV_COLUMNS = ("Date", "Merchant", "Kind", "Items", "Fees", "Taxes", "Discount", "Total")


def user_orders(
    landing_dir: Path, user_id: str, kinds: dict[str, str] | None = None
) -> list[PurchaseOrder]:
    """Every landed receipt of this user, newest bill first, with the kinds they changed."""
    kinds = kinds or {}
    orders = []
    for path in sorted((landing_dir / SOURCE).glob("events-*.jsonl")):
        event = EventEnvelope.model_validate_json(path.read_text())
        if event.user_id == user_id:
            order = event.order()
            if order.order_id in kinds:
                order = order.model_copy(update={"channel": Channel(kinds[order.order_id])})
            orders.append(order)
    return sorted(orders, key=lambda order: (order.order_date, order.order_id), reverse=True)


def monthly_spend(orders: list[PurchaseOrder]) -> list[dict]:
    """One row per month, newest first: receipts, items, fees, taxes, discounts and total."""
    months: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    counts: dict[str, int] = defaultdict(int)
    for order in orders:
        month = order.order_date.strftime("%Y-%m")
        row = months[month]
        counts[month] += 1
        row["items"] += order.item_total
        row["fees"] += order.fees_total
        row["taxes"] += order.taxes
        row["discounts"] += order.discount
        row["total"] += order.total
    return [
        {"month": month, "orders": counts[month]}
        | {name: str(months[month][name]) for name in AMOUNTS}
        for month in sorted(months, reverse=True)
    ]


def spend_by_kind(orders: list[PurchaseOrder]) -> list[dict]:
    """Each month split by kind of spend (grocery app, bill, store, ...), biggest first.

    The kind is the order's channel, the same column gold.monthly_spend groups by.
    """
    totals: dict[tuple[str, str], Decimal] = defaultdict(lambda: ZERO)
    counts: dict[tuple[str, str], int] = defaultdict(int)
    for order in orders:
        key = (order.order_date.strftime("%Y-%m"), str(order.channel))
        totals[key] += order.total
        counts[key] += 1
    newest_and_biggest = sorted(totals, key=lambda key: (key[0], totals[key]), reverse=True)
    return [
        {
            "month": month,
            "kind": kind,
            "orders": counts[month, kind],
            "total": str(totals[month, kind]),
        }
        for month, kind in newest_and_biggest
    ]


def _cell(text: str) -> str:
    """A merchant name that starts like a formula is shown as text in Excel and Sheets."""
    return f"'{text}" if text[:1] in ("=", "+", "-", "@") else text


def receipts_csv(orders: list[PurchaseOrder]) -> str:
    """One row per receipt, newest first, for Excel or Google Sheets."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_COLUMNS)
    for order in orders:
        writer.writerow(
            [
                order.order_date.isoformat(),
                _cell(order.merchant),
                str(order.channel),
                order.item_total,
                order.fees_total,
                order.taxes,
                order.discount,
                order.total,
            ]
        )
    return out.getvalue()


def summary(order: PurchaseOrder) -> dict:
    """What the app shows for one receipt."""
    return {
        "receipt_id": order.order_id,
        "merchant": order.merchant,
        "channel": order.channel,
        "date": order.order_date.isoformat(),
        "lines": [
            {
                "name": line.name,
                "quantity": str(line.quantity),
                "unit_price": str(line.unit_price),
                "line_total": str(line.line_total),
            }
            for line in order.lines
        ],
        "items": str(order.item_total),
        "fees": str(order.fees_total),
        "taxes": str(order.taxes),
        "discount": str(order.discount),
        "total": str(order.total),
    }
