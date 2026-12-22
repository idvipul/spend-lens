"""Sample Indian household purchases, made up but realistic, for building and testing.

The output looks like what an app or biller would export: one JSON object per order
or bill, in files named raw-YYYY-MM.jsonl. App and biller names are fictional.
A small share of records gets a known defect, so the quarantine step has real work.
The same seed always gives exactly the same files.
"""

import json
import logging
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")
CENT = Decimal("0.01")
DEFECT_RATE = 0.02
DEFECTS = ("wrong_total", "missing_merchant", "negative_quantity", "duplicate")


@dataclass(frozen=True)
class App:
    name: str
    code: str
    channel: str
    free_delivery_above: int
    delivery_fee: int
    small_cart_below: int = 0
    small_cart_fee: int = 0
    handling_fee: int = 0
    platform_fee: int = 0
    packaging_fee: int = 0
    food_gst: bool = False


APPS = (
    App("QuickCart", "qc", "grocery_app", 199, 30, 99, 15, handling_fee=9),
    App("TenMin Mart", "tm", "grocery_app", 249, 25, 149, 20, handling_fee=6, platform_fee=2),
    App("DailyBasket", "db", "grocery_app", 500, 40),
    App(
        "FoodRun",
        "fr",
        "food_delivery",
        10**6,
        35,
        platform_fee=10,
        packaging_fee=15,
        food_gst=True,
    ),
    App("ShopKart", "sk", "online_shopping", 499, 40),
)

GROCERY = [
    ("Toned milk 500 ml", 28),
    ("Curd 400 g", 35),
    ("Paneer 200 g", 90),
    ("Eggs 6 pcs", 48),
    ("Whole wheat atta 5 kg", 260),
    ("Basmati rice 1 kg", 120),
    ("Toor dal 1 kg", 160),
    ("Sunflower oil 1 L", 155),
    ("Tea 250 g", 140),
    ("Onion 1 kg", 40),
    ("Potato 1 kg", 35),
    ("Bananas 6 pcs", 50),
    ("Brown bread 400 g", 45),
    ("Dishwash liquid 500 ml", 99),
]
FOOD = [
    ("Veg biryani", 220),
    ("Paneer butter masala", 240),
    ("Butter naan", 45),
    ("Masala dosa", 120),
    ("Chole bhature", 160),
    ("Cold coffee", 150),
]
SHOPPING = [
    ("Phone cover", 299),
    ("USB-C cable", 349),
    ("Cotton T-shirt", 499),
    ("Water bottle", 399),
    ("Notebook pack of 5", 250),
    ("Bedsheet", 899),
]
# Busier in the morning and evening, like real ordering apps.
HOUR_WEIGHTS = [0, 0, 0, 0, 0, 1, 3, 6, 8, 7, 5, 4, 6, 6, 4, 4, 5, 7, 9, 10, 10, 8, 5, 2]


def money(value: Decimal | int | float | str) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def _when(rng: random.Random, day: date) -> datetime:
    hour = rng.choices(range(24), weights=HOUR_WEIGHTS)[0]
    return datetime(day.year, day.month, day.day, hour, rng.randint(0, 59), tzinfo=IST)


def _line(name: str, price: int, quantity: int, drift: float) -> dict:
    unit_price = money(price * drift)
    return {
        "name": name,
        "quantity": str(quantity),
        "unit_price": str(unit_price),
        "line_total": str(money(unit_price * quantity)),
    }


def build_app_order(rng: random.Random, app: App, user_id: str, seq: int, when: datetime) -> dict:
    catalogue = {"grocery_app": GROCERY, "food_delivery": FOOD}.get(app.channel, SHOPPING)
    picks = rng.sample(catalogue, k=rng.randint(1, 4 if app.channel == "online_shopping" else 6))
    lines = [_line(n, p, rng.choice([1, 1, 1, 2, 3]), rng.uniform(0.95, 1.08)) for n, p in picks]
    items = sum(Decimal(line["line_total"]) for line in lines)

    fees = []
    if items < app.free_delivery_above:
        fees.append(("delivery", app.delivery_fee))
    if items < app.small_cart_below:
        fees.append(("small_cart", app.small_cart_fee))
    fees += [("handling", app.handling_fee), ("platform", app.platform_fee)]
    fees.append(("packaging", app.packaging_fee))
    fees = [{"type": t, "amount": str(money(a))} for t, a in fees if a]

    taxes = money(items * Decimal("0.05")) if app.food_gst else money(0)
    discount = money(items * Decimal("0.10")) if rng.random() < 0.15 else money(0)
    exact = items + sum(Decimal(f["amount"]) for f in fees) + taxes - discount
    total = exact.quantize(Decimal(1), rounding=ROUND_HALF_UP) if app.food_gst else exact
    return {
        "order_id": f"{app.code}_{user_id}_{when:%Y%m}_{seq:05d}",
        "user_id": user_id,
        "merchant": app.name,
        "channel": app.channel,
        "ordered_at": when.isoformat(),
        "lines": lines,
        "fees": fees,
        "discount": str(discount),
        "taxes": str(taxes),
        "round_off": str(money(total - exact)),
        "item_total": str(money(items)),
        "total": str(money(total)),
    }


def build_bills(rng: random.Random, user_id: str, month: date, months_in: int) -> list[dict]:
    """A monthly electricity bill and a streaming plan that rises from ₹149 to ₹179."""
    units = rng.randint(120, 320)
    exact = money(units * Decimal("6.85"))
    total = exact.quantize(Decimal(1), rounding=ROUND_HALF_UP)
    power = {
        "order_id": f"cp_{user_id}_{month:%Y%m}",
        "user_id": user_id,
        "merchant": "City Power",
        "channel": "bill",
        "ordered_at": _when(rng, month.replace(day=5)).isoformat(),
        "lines": [
            {
                "name": f"Electricity, {units} units",
                "quantity": "1",
                "unit_price": str(exact),
                "line_total": str(exact),
            }
        ],
        "fees": [],
        "discount": "0.00",
        "taxes": "0.00",
        "round_off": str(money(total - exact)),
        "item_total": str(exact),
        "total": str(money(total)),
    }
    price = 149 if months_in < 2 else 179
    plan = {
        "order_id": f"sb_{user_id}_{month:%Y%m}",
        "user_id": user_id,
        "merchant": "StreamBox",
        "channel": "subscription",
        "ordered_at": _when(rng, month.replace(day=12)).isoformat(),
        "lines": [_line("Monthly plan", price, 1, 1)],
        "fees": [],
        "discount": "0.00",
        "taxes": "0.00",
        "round_off": "0.00",
        "item_total": str(money(price)),
        "total": str(money(price)),
    }
    return [power, plan]


def apply_defect(rng: random.Random, record: dict) -> tuple[dict, str]:
    defect = rng.choice(DEFECTS)
    record = json.loads(json.dumps(record))
    if defect == "wrong_total":
        record["total"] = str(money(Decimal(record["total"]) + 50))
    elif defect == "missing_merchant":
        record["merchant"] = ""
    elif defect == "negative_quantity":
        record["lines"][0]["quantity"] = "-1"
    return record, defect


def generate(out_dir: Path, *, users: int, months: int, start: date, seed: int) -> dict:
    """Write one raw-YYYY-MM.jsonl file per month; return the record and defect counts."""
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    counts: dict = {"records": 0, "defects": dict.fromkeys(DEFECTS, 0)}
    month = start.replace(day=1)
    for months_in in range(months):
        records = []
        for u in range(1, users + 1):
            user_id = f"u_{u:04d}"
            for app in APPS:
                n = {"grocery_app": 3, "food_delivery": 3, "online_shopping": 1}[app.channel]
                for _ in range(rng.randint(0, n)):
                    when = _when(rng, month + timedelta(days=rng.randint(0, 27)))
                    records.append(build_app_order(rng, app, user_id, len(records) + 1, when))
            records += build_bills(rng, user_id, month, months_in)
        for i in range(len(records)):
            if rng.random() < DEFECT_RATE:
                record = records[i]
                records[i], defect = apply_defect(rng, record)
                counts["defects"][defect] += 1
                if defect == "duplicate":
                    records.append(record)
        path = out_dir / f"raw-{month:%Y-%m}.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in records))
        counts["records"] += len(records)
        logger.info("wrote %s: %d records", path, len(records), extra={"records": len(records)})
        month = (month + timedelta(days=32)).replace(day=1)
    return counts
