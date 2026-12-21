import json
import random
from datetime import date, datetime

from spendlens.contracts import PurchaseOrder
from spendlens.ingest.synthetic import APPS, build_app_order, build_bills, generate


def _as_order(record: dict) -> PurchaseOrder:
    fields = {k: v for k, v in record.items() if k not in ("user_id", "ordered_at")}
    return PurchaseOrder.model_validate({**fields, "order_date": record["ordered_at"][:10]})


def test_every_app_order_passes_the_contract():
    rng = random.Random(1)
    when = datetime(2026, 11, 14, 9, 30)
    for seq in range(200):
        app = APPS[seq % len(APPS)]
        _as_order(build_app_order(rng, app, "u_0001", seq, when))


def test_bills_pass_and_streaming_price_rises_in_month_three():
    rng = random.Random(2)
    first = build_bills(rng, "u_0001", date(2026, 9, 1), months_in=0)
    third = build_bills(rng, "u_0001", date(2026, 11, 1), months_in=2)
    for record in first + third:
        _as_order(record)
    assert first[1]["total"] == "149.00"
    assert third[1]["total"] == "179.00"


def test_same_seed_gives_identical_files(tmp_path):
    generate(tmp_path / "a", users=5, months=2, start=date(2026, 9, 1), seed=7)
    generate(tmp_path / "b", users=5, months=2, start=date(2026, 9, 1), seed=7)
    for name in ("raw-2026-09.jsonl", "raw-2026-10.jsonl"):
        assert (tmp_path / "a" / name).read_text() == (tmp_path / "b" / name).read_text()


def test_order_ids_are_unique_apart_from_planted_duplicates(tmp_path):
    counts = generate(tmp_path, users=30, months=3, start=date(2026, 9, 1), seed=3)
    ids = [
        json.loads(line)["order_id"]
        for path in sorted(tmp_path.glob("raw-*.jsonl"))
        for line in path.read_text().splitlines()
    ]
    assert len(ids) == counts["records"]
    assert len(ids) - len(set(ids)) == counts["defects"]["duplicate"]
