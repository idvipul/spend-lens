"""Turn raw records into checked events: good ones to landing, bad ones to quarantine.

Landing is where the pipeline picks events up. Quarantine keeps every record that
failed, with the reason, so nothing is lost and every failure can be looked at.
Duplicates are not removed here; the pipeline's silver step drops them by event_id.
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from spendlens.contracts import EventEnvelope, PurchaseOrder

logger = logging.getLogger(__name__)


@dataclass
class LandingResult:
    landed: int = 0
    quarantined: int = 0
    reasons: dict[str, int] = field(default_factory=dict)


def to_event(record: dict, *, source: str, ingested_at: datetime) -> EventEnvelope:
    """One raw record to one event. Raises ValueError or ValidationError if it doesn't fit."""
    ordered_at = datetime.fromisoformat(record["ordered_at"])
    order_fields = {k: v for k, v in record.items() if k not in ("user_id", "ordered_at")}
    order = PurchaseOrder.model_validate({**order_fields, "order_date": ordered_at.date()})
    return EventEnvelope.for_order(
        order,
        source=source,
        user_id=record["user_id"],
        event_time=ordered_at,
        ingested_at=ingested_at,
    )


def _reason(error: Exception) -> str:
    """A short, stable reason to count and report, without the record's data."""
    if isinstance(error, ValidationError):
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"]) or "order"
        return f"{where}: {first['msg']}"
    if isinstance(error, KeyError):
        return f"missing field: {error.args[0]}"
    return f"{type(error).__name__}: {error}"


def land_file(
    raw_file: Path,
    *,
    source: str,
    landing_dir: Path,
    quarantine_dir: Path,
    ingested_at: datetime | None = None,
) -> LandingResult:
    """Check every line of one raw file and write the landing and quarantine files."""
    ingested_at = ingested_at or datetime.now(UTC)
    result = LandingResult()
    good, bad = [], []
    for line_no, line in enumerate(raw_file.read_text().splitlines(), start=1):
        try:
            record = json.loads(line)
            event = to_event(record, source=source, ingested_at=ingested_at)
        except (ValueError, KeyError, TypeError) as error:
            reason = _reason(error)
            result.reasons[reason] = result.reasons.get(reason, 0) + 1
            bad.append({"file": raw_file.name, "line": line_no, "reason": reason, "raw": line})
            logger.warning("quarantined %s line %d: %s", raw_file.name, line_no, reason)
            continue
        good.append(event.model_dump_json())

    out_name = raw_file.name.replace("raw-", "events-")
    _write(landing_dir / source / out_name, good)
    _write(quarantine_dir / source / out_name, [json.dumps(b) for b in bad])
    result.landed, result.quarantined = len(good), len(bad)
    logger.info(
        "%s: landed %d, quarantined %d",
        raw_file.name,
        result.landed,
        result.quarantined,
        extra={"file": raw_file.name, "landed": result.landed, "quarantined": result.quarantined},
    )
    return result


def _write(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(line + "\n" for line in lines))
