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


def receipt_id(path: Path, user_id: str) -> str:
    digest = hashlib.sha256(user_id.encode() + b"|" + path.read_bytes()).hexdigest()
    return f"rcpt_{digest[:24]}"


def _money(text: str) -> Decimal:
    return Decimal(text).quantize(CENT)


def _line(line) -> dict:
    if line.line_total is None:
        raise ValueError(f"no amount for the item {line.name!r}")
    quantity, total = Decimal(line.quantity or "1"), _money(line.line_total)
    if quantity == 0:
        raise ValueError(f"quantity 0 for the item {line.name!r}")
    # Many receipts print only the line's amount; the contract then checks the division.
    price = _money(line.unit_price) if line.unit_price else (total / quantity).quantize(CENT)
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
        order_id = receipt_id(path, user_id)
        landed = landing_dir / SOURCE / f"events-{order_id}.jsonl"
        quarantined = quarantine_dir / SOURCE / f"events-{order_id}.jsonl"
        if landed.exists():
            result.skipped += 1
            continue
        receipt = None
        try:
            reading = read_receipt(client, path, model=model, effort=effort)
            receipt = reading.receipt
            result.input_tokens += reading.input_tokens
            result.output_tokens += reading.output_tokens
            order = to_order(receipt, order_id)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
            raise  # every other file would fail the same way
        except anthropic.APIError as error:
            # Not the receipt's fault, so it isn't quarantined: run the command again.
            logger.error("could not read %s: %s", path.name, error)
            result.failed += 1
            continue
        except ValueError as error:
            reason = _reason(error)
            fields = receipt.model_dump(mode="json") if receipt else None
            bad = {"file": path.name, "reason": reason, "receipt": fields}
            _write(quarantined, json.dumps(bad))
            result.quarantined += 1
            result.reasons[path.name] = reason
            logger.warning("quarantined %s: %s", path.name, reason)
            continue
        event = EventEnvelope.for_order(
            order,
            source=SOURCE,
            user_id=user_id,
            event_time=datetime.combine(order.order_date, time(12), INDIA),
            ingested_at=datetime.now(UTC),
        )
        _write(landed, event.model_dump_json())
        quarantined.unlink(missing_ok=True)
        result.landed += 1
        logger.info("landed %s: %s, total %s", path.name, order.merchant, order.total)
    return result


__all__ = ["ReceiptsResult", "UnreadableReceipt", "land_receipts", "receipt_id", "to_order"]
