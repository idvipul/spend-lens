"""Download the packaged foods sold in India from Open Food Facts and land them.

Open Food Facts publishes its whole database every day as one compressed, tab-separated
file of about 1.6 GB. It is read as a stream and only the India rows are kept, so the big
file is never stored: about 26,000 products land in one small CSV. Expect 5 to 15 minutes,
and run it only when you want newer products. The data never goes into Git.

Contains information from Open Food Facts, made available under the Open Database License.
"""

import csv
import gzip
import logging
import urllib.request
from collections.abc import Iterable, Iterator
from pathlib import Path

logger = logging.getLogger(__name__)

PRODUCTS_URL = "https://static.openfoodfacts.org/data/en.openfoodfacts.org.products.csv.gz"
FILE_NAME = "openfoodfacts_india.csv"
COLUMNS = ("code", "product_name", "brands", "quantity", "categories_tags")
COUNTRY = "en:india"
MIN_PRODUCTS = 10_000  # far fewer than usual means the download or the source is broken


def india_rows(lines: Iterable[bytes]) -> Iterator[list[str]]:
    """The wanted columns of every India product. Raises ValueError if a column is gone."""
    lines = iter(lines)
    header = next(lines, b"").decode().rstrip("\n").split("\t")
    missing = {*COLUMNS, "countries_tags"} - set(header)
    if missing:
        raise ValueError(f"product file is missing columns: {', '.join(sorted(missing))}")
    wanted = [header.index(name) for name in COLUMNS]
    countries = header.index("countries_tags")
    for number, line in enumerate(lines, start=1):
        if number % 500_000 == 0:
            logger.info("read %d products so far", number)
        if COUNTRY.encode() not in line:  # skips most lines without splitting them
            continue
        fields = line.decode(errors="replace").rstrip("\n").split("\t")
        if len(fields) == len(header) and COUNTRY in fields[countries].split(","):
            yield [fields[i].strip() for i in wanted]


def download_products(
    landing_dir: Path, url: str = PRODUCTS_URL, min_products: int = MIN_PRODUCTS
) -> tuple[Path, int]:
    """Land the India products in landing_dir/products; return the file and its row count.

    Like the prices, it is written under a temporary name and checked first, so a failed
    download never replaces the last good file.
    """
    target = landing_dir / "products" / FILE_NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    request = urllib.request.Request(url, headers={"User-Agent": "spendlens"})
    count = 0
    try:
        with (
            urllib.request.urlopen(request, timeout=120) as response,
            gzip.open(response) as lines,
            partial.open("w", newline="", encoding="utf-8") as out,
        ):
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(COLUMNS)
            for row in india_rows(lines):
                writer.writerow(row)
                count += 1
        if count < min_products:
            raise ValueError(f"only {count} India products found, expected {min_products} or more")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    logger.info("landed %s: %d products", target, count, extra={"rows": count})
    return target, count
