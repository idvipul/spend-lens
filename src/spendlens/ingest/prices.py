"""Download India's retail food prices and land them for the pipeline.

The prices are collected by the Department of Consumer Affairs, Government of India, and
republished by the World Food Programme (WFP) as one CSV on the Humanitarian Data Exchange,
under CC BY-IGO: monthly retail prices for five zones of India, with history back to 1994.
The file is about 26 MB and is replaced on every download. It never goes into Git.
"""

import csv
import logging
import shutil
import urllib.request
from pathlib import Path

logger = logging.getLogger(__name__)

PRICES_URL = (
    "https://data.humdata.org/dataset/dc663585-4b6f-46ae-a6d6-b2f3e4ea32b5"
    "/resource/3b1ff071-6b01-4998-aa62-2f3efb5d4888/download/wfp_food_prices_ind.csv"
)
FILE_NAME = "wfp_food_prices_ind.csv"
# The columns the silver step needs. More may come and go without breaking anything.
REQUIRED_COLUMNS = {
    "date",
    "market",
    "category",
    "commodity",
    "unit",
    "pricetype",
    "currency",
    "price",
}


def check_columns(path: Path) -> None:
    """Raise ValueError if the file is not the price CSV we expect, like an error page."""
    with path.open(newline="", encoding="utf-8") as file:
        header = set(next(csv.reader(file), []))
    missing = REQUIRED_COLUMNS - header
    if missing:
        raise ValueError(f"price file is missing columns: {', '.join(sorted(missing))}")


def download_prices(landing_dir: Path, url: str = PRICES_URL) -> Path:
    """Download the price CSV to landing_dir/prices and return its path.

    It is written under a temporary name and checked first, so a failed or changed
    download never replaces the last good file.
    """
    target = landing_dir / "prices" / FILE_NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    request = urllib.request.Request(url, headers={"User-Agent": "spendlens"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as out:
            shutil.copyfileobj(response, out)
        check_columns(partial)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    size = target.stat().st_size
    logger.info("landed %s: %d bytes", target, size, extra={"file": target.name, "bytes": size})
    return target
