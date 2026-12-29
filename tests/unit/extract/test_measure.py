"""Scoring is only useful if the labels are read correctly, so most tests are about labels."""

import json
from datetime import date
from decimal import Decimal

import pytest

from spendlens.extract import measure as m
from spendlens.extract.receipt import Receipt


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("05/12/2026", date(2026, 12, 5)),
        ("23-06-18", date(2018, 6, 23)),
        ("22 MAR 2018", date(2018, 3, 22)),
        ("(06/12/2016)", date(2016, 12, 6)),
        ("12/28/2017", None),
    ],
)
def test_dates_are_read_day_first(text, expected):
    assert m.day_first_date(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [("60.000", 60000), ("Rp 1,944,000", 1944000), ("365000.00", 365000), ("", None), (None, None)],
)
def test_rupiah_amounts(text, expected):
    assert m.rupiah(text) == (None if expected is None else Decimal(expected))


def test_cord_labels_with_one_item_or_none():
    one = {"gt_parse": {"menu": {"nm": "Tea", "price": "3.000"}, "total": {"total_price": "3.000"}}}
    assert m.cord_answer(json.dumps(one)) == {"total": "3000", "items": ["3000"]}
    assert m.cord_answer(json.dumps({"gt_parse": {}})) == {"total": None, "items": []}


def test_score_counts_each_labelled_field(reading):
    receipt = Receipt.model_validate(reading)
    label = {"merchant": "GREEN BASKET STORES.", "date": "2026-12-05", "total": "331.00"}
    label["items"] = ["56", "60", "60"]
    assert m.score(label, receipt) == {
        "merchant": (1, 1),
        "date": (1, 1),
        "total": (0, 1),
        "items": (2, 3),
    }
    assert m.score(label, None)["items"] == (0, 3)
    assert m.score({"merchant": None, "date": None, "total": None}, receipt) == {}


def test_a_second_run_reads_nothing_again(tmp_path, monkeypatch, claude, client, reading):
    def fetch(folder, limit):
        for name in ("a.jpg", "b.jpg"):
            (folder / name).write_bytes(b"image")
        return {
            "a.jpg": {"date": "2026-12-05", "total": "330"},
            "b.jpg": {"date": "2026-12-06", "total": "330"},
        }

    monkeypatch.setitem(m.FETCH, "sroie", fetch)
    claude.reply(reading)
    claude.reply(reading)

    first = m.measure(client, "sroie", limit=2, folder=tmp_path)
    assert first["scores"] == {"date": (1, 2), "total": (2, 2)}
    assert (first["new"], first["input_tokens"]) == (2, 2000)
    assert "b.jpg,date,2026-12-06,2026-12-05" in first["mistakes"].read_text()

    second = m.measure(client, "sroie", limit=2, folder=tmp_path)
    assert (second["new"], second["scores"]) == (0, first["scores"])
    assert len(claude.requests) == 2
