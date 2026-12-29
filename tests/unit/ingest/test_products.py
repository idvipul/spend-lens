"""Downloading products: only India rows land, and bad files never replace a good one."""

import csv
import gzip

import pytest

from spendlens.ingest.products import download_products

HEADER = "code\turl\tproduct_name\tquantity\tbrands\tcategories_tags\tcountries_tags\n"
MILK = '1\tu\tToned "Fresh" Milk\t500 ml\tSunrise\ten:dairies,en:milks\ten:france,en:india\n'
FRENCH = "2\tu\tBeurre\t250 g\tNord\ten:butters\ten:france\n"
# "en:india" is in the line, but it is another country's tag.
ISLANDS = "3\tu\tTea\t100 g\tOcean\ten:teas\ten:indian-ocean-islands\n"


def _source(path, text):
    path.write_bytes(gzip.compress(text.encode()))
    return path.as_uri()


def test_only_india_products_land_with_the_wanted_columns(tmp_path):
    url = _source(tmp_path / "all.csv.gz", HEADER + MILK + FRENCH + ISLANDS)

    path, count = download_products(tmp_path / "landing", url=url, min_products=1)

    assert count == 1
    with path.open(newline="") as file:
        rows = list(csv.DictReader(file))
    assert rows == [
        {
            "code": "1",
            "product_name": 'Toned "Fresh" Milk',
            "brands": "Sunrise",
            "quantity": "500 ml",
            "categories_tags": "en:dairies,en:milks",
        }
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (HEADER + FRENCH, "only 0 India products"),
        ("code\tproduct_name\n1\tMilk\n", "missing columns: brands, categories_tags"),
    ],
)
def test_a_bad_file_does_not_replace_the_last_good_one(tmp_path, text, message):
    good = _source(tmp_path / "good.csv.gz", HEADER + MILK)
    path, _ = download_products(tmp_path / "landing", url=good, min_products=1)
    before = path.read_text()

    with pytest.raises(ValueError, match=message):
        download_products(
            tmp_path / "landing", url=_source(tmp_path / "bad.csv.gz", text), min_products=1
        )

    assert path.read_text() == before
    assert list(path.parent.iterdir()) == [path]
