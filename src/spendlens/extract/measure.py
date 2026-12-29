"""Measure how well the model reads receipts, on public receipts with known answers.

  sroie   scanned receipts from Malaysia: merchant, date and total
  cord    receipt photos from Indonesia: total and the amount of each item

Neither is Indian, because no open set of labelled Indian receipts was found, so treat the
result as an estimate. Answers are kept in data/eval, so a second run with the same model
and prompt costs nothing.
"""

import csv
import hashlib
import json
import logging
import re
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path

from spendlens.extract.receipt import (
    EFFORT,
    MODEL,
    PROMPT,
    Receipt,
    UnreadableReceipt,
    read_receipt,
)

logger = logging.getLogger(__name__)

SROIE_URL = (
    "https://huggingface.co/datasets/Voxel51/scanned_receipts/resolve/"
    "3ddf1beda2f4d1cd56efa11503c0ab87edb2de80"
)
CORD_URL = "https://datasets-server.huggingface.co/rows"
CORD_SIZE, CORD_PAGE = 100, 20
DATE_FORMATS = ("%d %m %Y", "%d %m %y", "%d %b %Y", "%d %b %y", "%d %B %Y", "%Y %m %d", "%Y%m%d")
SAME_NAME = 0.85
WORKERS = 4


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "spendlens"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


# --- Labels ---------------------------------------------------------------------------


def day_first_date(text: str) -> date | None:
    plain = re.sub(r"[^\w]+", " ", text).strip()
    for date_format in DATE_FORMATS:
        try:
            return datetime.strptime(plain, date_format).date()
        except ValueError:
            continue
    return None


def rupiah(text) -> Decimal | None:
    """Indonesian amounts have no cents in use: 'Rp 60.000', '60,000' and '60000.00' are 60000."""
    if not isinstance(text, str):
        return None
    digits = re.sub(r"\D", "", re.sub(r"[.,]\d{2}$", "", text.strip()))
    return Decimal(digits) if digits else None


def sroie_answer(sample: dict) -> dict:
    total = re.sub(r"[^\d.]", "", sample.get("total") or "")
    day = day_first_date(sample.get("date") or "")
    return {
        "merchant": sample.get("company") or None,
        "date": day.isoformat() if day else None,
        "total": total or None,
    }


def cord_answer(ground_truth: str) -> dict:
    fields = json.loads(ground_truth)["gt_parse"]
    menu, total = fields.get("menu") or [], fields.get("total") or {}
    menu = [menu] if isinstance(menu, dict) else menu
    total = total[0] if isinstance(total, list) else total
    amounts = [rupiah(item.get("price")) for item in menu if isinstance(item, dict)]
    amount = rupiah(total.get("total_price"))
    return {
        "total": str(amount) if amount is not None else None,
        "items": [str(a) for a in amounts if a is not None],
    }


# --- Downloads ------------------------------------------------------------------------


def fetch_sroie(folder: Path, limit: int) -> dict[str, dict]:
    labels = folder / "labels.json"
    if not labels.exists():
        samples = json.loads(_get(f"{SROIE_URL}/samples.json"))["samples"]
        answers = {Path(s["filepath"]).name: sroie_answer(s) for s in samples}
        labels.write_text(json.dumps(answers))
    answers = json.loads(labels.read_text())
    # A fixed, mixed sample: file names are grouped by shop, so take them in hash order.
    names = sorted(answers, key=lambda name: hashlib.sha256(name.encode()).hexdigest())[:limit]
    missing = [name for name in names if not (folder / name).exists()]
    with ThreadPoolExecutor(WORKERS) as pool:
        images = pool.map(lambda name: _get(f"{SROIE_URL}/data/{name}"), missing)
        for name, image in zip(missing, images, strict=True):
            (folder / name).write_bytes(image)
    return {name: answers[name] for name in names}


def fetch_cord(folder: Path, limit: int) -> dict[str, dict]:
    labels = folder / "labels.json"
    answers = json.loads(labels.read_text()) if labels.exists() else {}
    limit = min(limit, CORD_SIZE)
    for offset in range(0, limit, CORD_PAGE):
        if all(f"cord-{row:03d}.jpg" in answers for row in range(offset, offset + CORD_PAGE)):
            continue
        query = {"dataset": "naver-clova-ix/cord-v2", "config": "default", "split": "test"}
        query |= {"offset": offset, "length": CORD_PAGE}
        page = json.loads(_get(f"{CORD_URL}?{urllib.parse.urlencode(query)}"))
        for item in page["rows"]:
            name = f"cord-{item['row_idx']:03d}.jpg"
            (folder / name).write_bytes(_get(item["row"]["image"]["src"]))
            answers[name] = cord_answer(item["row"]["ground_truth"])
        labels.write_text(json.dumps(answers))
    return {name: answers[name] for name in sorted(answers)[:limit]}


FETCH = {"sroie": fetch_sroie, "cord": fetch_cord}


# --- Scoring --------------------------------------------------------------------------


def same_name(left: str, right: str) -> bool:
    left, right = (re.sub(r"[\W_]+", "", text.upper()) for text in (left, right))
    return SequenceMatcher(None, left, right).ratio() >= SAME_NAME


def score(answer: dict, receipt: Receipt | None) -> dict[str, tuple[int, int]]:
    """For each labelled field: how many are right, out of how many. No reading is all wrong."""
    result = {}
    if answer.get("merchant"):
        right = bool(receipt and receipt.merchant) and same_name(
            answer["merchant"], receipt.merchant
        )
        result["merchant"] = (int(right), 1)
    if answer.get("date"):
        right = bool(receipt and receipt.purchase_date) and (
            receipt.purchase_date.isoformat() == answer["date"]
        )
        result["date"] = (int(right), 1)
    if answer.get("total"):
        right = bool(receipt and receipt.total) and (
            Decimal(receipt.total) == Decimal(answer["total"])
        )
        result["total"] = (int(right), 1)
    if answer.get("items"):
        wanted = Counter(Decimal(amount) for amount in answer["items"])
        lines = receipt.lines if receipt else []
        found = Counter(Decimal(line.line_total) for line in lines if line.line_total)
        result["items"] = ((wanted & found).total(), wanted.total())
    return result


def _prompt_version(effort: str) -> str:
    text = PROMPT + json.dumps(Receipt.model_json_schema(), sort_keys=True) + effort
    return hashlib.sha256(text.encode()).hexdigest()[:8]


def measure(
    client,
    dataset: str,
    *,
    limit: int,
    folder: Path,
    model: str = MODEL,
    effort: str = EFFORT,
) -> dict:
    """Read a sample of the dataset and compare it with the labels."""
    folder = folder / dataset
    folder.mkdir(parents=True, exist_ok=True)
    answers = FETCH[dataset](folder, limit)
    run = f"{model}-{_prompt_version(effort)}"
    kept = folder / f"answers-{run}.json"
    readings = json.loads(kept.read_text()) if kept.exists() else {}

    def read(name: str) -> tuple[str, dict]:
        try:
            reading = read_receipt(client, folder / name, model=model, effort=effort)
        except UnreadableReceipt as error:
            logger.warning("%s: %s", name, error)
            return name, {"receipt": None, "tokens": [0, 0]}
        tokens = [reading.input_tokens, reading.output_tokens]
        return name, {"receipt": reading.receipt.model_dump(mode="json"), "tokens": tokens}

    new = [name for name in answers if name not in readings]
    with ThreadPoolExecutor(WORKERS) as pool:
        # Saved one by one, so a run that stops half way keeps what was paid for.
        for done, (name, reading) in enumerate(pool.map(read, new), start=1):
            readings[name] = reading
            kept.write_text(json.dumps(readings))
            if done % 10 == 0:
                logger.info("read %d of %d receipts", done, len(new))

    totals: dict[str, list[int]] = {}
    mistakes = []
    for name, answer in answers.items():
        fields = readings[name]["receipt"]
        receipt = Receipt.model_validate(fields) if fields else None
        for field, (right, labelled) in score(answer, receipt).items():
            so_far = totals.setdefault(field, [0, 0])
            so_far[0] += right
            so_far[1] += labelled
            if right < labelled:
                mistakes.append((name, field, answer[field], _read_value(receipt, field)))
    report = folder / f"mistakes-{run}.csv"
    with report.open("w", newline="") as file:
        csv.writer(file).writerows([("file", "field", "label", "model"), *mistakes])
    tokens = [readings[name]["tokens"] for name in new]
    return {
        "receipts": len(answers),
        "new": len(new),
        "scores": {field: tuple(counts) for field, counts in totals.items()},
        "input_tokens": sum(t[0] for t in tokens),
        "output_tokens": sum(t[1] for t in tokens),
        "mistakes": report,
    }


def _read_value(receipt: Receipt | None, field: str):
    if receipt is None:
        return "not read"
    if field == "items":
        return [line.line_total for line in receipt.lines]
    return getattr(receipt, "purchase_date" if field == "date" else field)
