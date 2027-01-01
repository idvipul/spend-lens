"""A monthly budget: one limit per person, and how much of it this month has used.

The limit is kept in budgets/<user>.json. What counts as this month is India time, the
same as the daily upload limit, and spend is the total of this month's receipts, the
same sum as Spend by month. At 80% the budget is "near", past 100% it is "over".
"""

import json
import tempfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from spendlens.contracts import PurchaseOrder
from spendlens.extract.land import INDIA

NEAR = Decimal("0.8")
MAX_LIMIT = Decimal("10000000")  # one crore a month is plenty for a household


def _path(budgets_dir: Path, user: str) -> Path:
    return budgets_dir / f"{user}.json"


def load_limit(budgets_dir: Path, user: str) -> Decimal | None:
    path = _path(budgets_dir, user)
    if not path.exists():
        return None
    return Decimal(json.loads(path.read_text())["monthly"])


def save_limit(budgets_dir: Path, user: str, monthly: Decimal) -> None:
    """Write the whole file at once, so a half-written file is never read."""
    budgets_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=budgets_dir, delete=False) as handle:
        json.dump({"monthly": str(monthly)}, handle)
    Path(handle.name).replace(_path(budgets_dir, user))


def remove_limit(budgets_dir: Path, user: str) -> None:
    _path(budgets_dir, user).unlink(missing_ok=True)


def this_month() -> date:
    return datetime.now(INDIA).date().replace(day=1)


def budget_status(orders: list[PurchaseOrder], limit: Decimal | None, month: date) -> dict:
    """This month's spend against the limit, ready for the page."""
    spent = sum(
        (order.total for order in orders if order.order_date.replace(day=1) == month),
        Decimal("0.00"),
    )
    status = {"month": month.strftime("%Y-%m"), "spent": str(spent), "monthly": None}
    if limit is None:
        return status
    left = limit - spent
    state = "over" if spent > limit else "near" if spent >= limit * NEAR else "ok"
    return status | {
        "monthly": str(limit),
        "left": str(max(left, Decimal("0.00"))),
        "over_by": str(max(-left, Decimal("0.00"))),
        "percent": int(spent * 100 / limit),
        "state": state,
    }
