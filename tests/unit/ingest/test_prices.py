"""Downloading the price file: good files land, bad ones never replace a good one."""

import pytest

from spendlens.ingest.prices import FILE_NAME, download_prices

HEADER = "date,market,category,commodity,unit,pricetype,currency,price\n"
ROW = "2026-10-15,North Zone,vegetables and fruits,Onions,KG,Retail,INR,31.86\n"


def test_a_good_file_lands_under_prices(tmp_path):
    source = tmp_path / "source.csv"
    source.write_text(HEADER + ROW)

    landed = download_prices(tmp_path / "landing", url=source.as_uri())

    assert landed == tmp_path / "landing" / "prices" / FILE_NAME
    assert landed.read_text() == HEADER + ROW


def test_a_changed_file_does_not_replace_the_last_good_one(tmp_path):
    good = tmp_path / "good.csv"
    good.write_text(HEADER + ROW)
    changed = tmp_path / "changed.csv"
    changed.write_text("date,market,commodity\n2026-11-15,North Zone,Onions\n")
    landed = download_prices(tmp_path / "landing", url=good.as_uri())

    with pytest.raises(ValueError, match="missing columns: category, currency, price"):
        download_prices(tmp_path / "landing", url=changed.as_uri())

    assert landed.read_text() == HEADER + ROW
    assert [p.name for p in landed.parent.iterdir()] == [FILE_NAME]
