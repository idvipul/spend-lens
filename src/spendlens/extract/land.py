"""Turn read receipts into the same checked events as every other purchase.

  data/receipts/*  ->  AI model  ->  contract check  ->  data/landing/receipts
                                                    \\->  data/quarantine/receipts

The order contract is the safety net: every line must be quantity x price, and items, fees,
taxes and discounts must add up to the printed total. A receipt that fails goes to
quarantine with the reason, never into the reports.

A receipt's id comes from the user and the file's bytes. The same file is read, paid for
and counted once, however often the command runs.
"""

import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from spendlens.contracts import EventEnvelope, PurchaseOrder
from spendlens.extract.receipt import EFFORT, MODEL, Receipt, UnreadableReceipt, read_receipt

logger = logging.getLogger(__name__)

SOURCE = "receipts"
INDIA = ZoneInfo("Asia/Kolkata")
CENT = Decimal("0.01")


@dataclass
class ReceiptsResult:
    landed: int = 0
    quarantined: int = 0
    skipped: int = 0
    failed: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    reasons: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Outcome:
    """What became of one receipt file."""

    status: Literal["landed", "quarantined", "skipped"]
    order_id: str
    order: PurchaseOrder | None = None
    reason: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0


def receipt_id_for(data: bytes, user_id: str) -> str:
    digest = hashlib.sha256(user_id.encode() + b"|" + data).hexdigest()
    return f"rcpt_{digest[:24]}"


def receipt_id(path: Path, user_id: str) -> str:
    return receipt_id_for(path.read_bytes(), user_id)


def _money(text: str) -> Decimal:
    return Decimal(text).quantize(CENT)


def _line(line) -> dict:
    if line.line_total is None:
        raise ValueError(f"no amount for the item {line.name!r}")
    quantity, total = Decimal(line.quantity or "1"), _money(line.line_total)
    if quantity == 0:
        raise ValueError(f"quantity 0 for the item {line.name!r}")
    # The line's amount is what was paid. Many receipts print only that, and Indian tax
    # invoices often print a rate before GST next to an amount that includes it (rate 904.76
    # plus tax 45.24 = 950.00). Either way the price paid per unit is amount / quantity.
    # A misread amount is still caught: the lines must add up to the printed total.
    price = _money(line.unit_price) if line.unit_price else None
    if price is None or (quantity * price).quantize(CENT) != total:
        price = (total / quantity).quantize(CENT)
    return {"name": line.name, "quantity": quantity, "unit_price": price, "line_total": total}


def to_order(receipt: Receipt, order_id: str) -> PurchaseOrder:
    """The receipt as a checked order. Raises ValueError with the reason if it doesn't fit."""
    for name in ("merchant", "purchase_date", "total"):
        if getattr(receipt, name) is None:
            raise ValueError(f"no {name} on the receipt")
    lines = [_line(line) for line in receipt.lines]
    return PurchaseOrder.model_validate(
        {
            "order_id": order_id,
            "merchant": receipt.merchant,
            "channel": receipt.channel,
            "order_date": receipt.purchase_date,
            "currency": (receipt.currency or "INR").upper(),
            "lines": lines,
            "fees": [{"type": fee.type, "amount": _money(fee.amount)} for fee in receipt.fees],
            "discount": _money(receipt.discount),
            "taxes": _money(receipt.taxes),
            "round_off": _money(receipt.round_off),
            "item_total": sum((line["line_total"] for line in lines), Decimal("0.00")),
            "total": _money(receipt.total),
        }
    )


def _reason(error: ValueError) -> str:
    if isinstance(error, ValidationError):
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        return f"{where}: {first['msg']}" if where else first["msg"]
    return str(error)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n")


def landed_path(landing_dir: Path, order_id: str) -> Path:
    return landing_dir / SOURCE / f"events-{order_id}.jsonl"


def land_one(
    client,
    path: Path,
    *,
    user_id: str,
    landing_dir: Path,
    quarantine_dir: Path,
    model: str = MODEL,
    effort: str = EFFORT,
    read=read_receipt,
) -> Outcome:
    """Read one file and write it to landing, or to quarantine with the reason.

    API errors pass through, because they are not the receipt's fault: try again later.
    """
    order_id = receipt_id(path, user_id)
    landed = landed_path(landing_dir, order_id)
    quarantined = quarantine_dir / SOURCE / f"events-{order_id}.jsonl"
    if landed.exists():
        event = EventEnvelope.model_validate_json(landed.read_text())
        return Outcome("skipped", order_id, order=event.order())
    receipt, tokens = None, (0, 0)
    try:
        reading = read(client, path, model=model, effort=effort)
        receipt, tokens = reading.receipt, (reading.input_tokens, reading.output_tokens)
        order = to_order(receipt, order_id)
    except UnreadableReceipt as error:
        reason = str(error)
    except ValueError as error:
        reason = _reason(error)
    else:
        event = EventEnvelope.for_order(
            order,
            source=SOURCE,
            user_id=user_id,
            event_time=datetime.combine(order.order_date, time(12), INDIA),
            ingested_at=datetime.now(UTC),
        )
        _write(landed, event.model_dump_json())
        quarantined.unlink(missing_ok=True)
        logger.info("landed %s: %s, total %s", path.name, order.merchant, order.total)
        return Outcome(
            "landed", order_id, order=order, input_tokens=tokens[0], output_tokens=tokens[1]
        )
    fields = receipt.model_dump(mode="json") if receipt else None
    _write(quarantined, json.dumps({"file": path.name, "reason": reason, "receipt": fields}))
    logger.warning("quarantined %s: %s", path.name, reason)
    return Outcome(
        "quarantined", order_id, reason=reason, input_tokens=tokens[0], output_tokens=tokens[1]
    )


def land_receipts(
    client,
    files: list[Path],
    *,
    user_id: str,
    landing_dir: Path,
    quarantine_dir: Path,
    model: str = MODEL,
    effort: str = EFFORT,
) -> ReceiptsResult:
    """Read each file once and write it to landing, or to quarantine with the reason."""
    import anthropic

    result = ReceiptsResult()
    for path in files:
        try:
            outcome = land_one(
                client,
                path,
                user_id=user_id,
                landing_dir=landing_dir,
                quarantine_dir=quarantine_dir,
                model=model,
                effort=effort,
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
            raise  # every other file would fail the same way
        except anthropic.APIError as error:
            # Not the receipt's fault, so it isn't quarantined: run the command again.
            logger.error("could not read %s: %s", path.name, error)
            result.failed += 1
            continue
        result.input_tokens += outcome.input_tokens
        result.output_tokens += outcome.output_tokens
        if outcome.status == "skipped":
            result.skipped += 1
        elif outcome.status == "landed":
            result.landed += 1
        else:
            result.quarantined += 1
            result.reasons[path.name] = outcome.reason or ""
    return result


__all__ = [
    "Outcome",
    "ReceiptsResult",
    "UnreadableReceipt",
    "land_one",
    "land_receipts",
    "landed_path",
    "receipt_id",
    "receipt_id_for",
    "to_order",
]
