"""The envelope every SpendLens event travels in, from files, Kafka or uploads.

The envelope says what happened, where it came from and when. A purchase record
travels inline in ``payload``. A document (PDF, photo, screenshot) never travels
itself: the event only points to where it is stored.
"""

import hashlib
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from spendlens.contracts.order import PurchaseOrder

SCHEMA_VERSION = 1


class EventType(StrEnum):
    PURCHASE_RECORD = "purchase.record.received"
    PURCHASE_DOCUMENT = "purchase.document.received"


def make_event_id(source: str, source_record_id: str) -> str:
    """Same source record in, same event_id out, so reloading data never double counts."""
    digest = hashlib.sha256(f"{source}|{source_record_id}".encode()).hexdigest()
    return f"evt_{digest[:24]}"


class EventEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str = Field(pattern=r"^evt_[0-9a-f]{24}$")
    event_type: EventType
    schema_version: int = Field(default=SCHEMA_VERSION, ge=1)
    source: str = Field(min_length=1)
    source_record_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    event_time: AwareDatetime
    ingested_at: AwareDatetime
    payload: dict[str, Any] | None = None
    storage_uri: str | None = None
    content_type: str | None = None

    @field_validator("event_time", "ingested_at")
    @classmethod
    def _to_utc(cls, value: datetime) -> datetime:
        """Store every time in UTC. Reports convert to India time (Asia/Kolkata) when shown."""
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def _check_shape(self) -> "EventEnvelope":
        if self.event_id != make_event_id(self.source, self.source_record_id):
            raise ValueError("event_id does not match source and source_record_id")
        if self.event_type is EventType.PURCHASE_RECORD:
            if self.payload is None:
                raise ValueError("purchase records need an inline payload")
            PurchaseOrder.model_validate(self.payload)
        elif not (self.storage_uri and self.content_type):
            raise ValueError("documents need storage_uri and content_type")
        return self

    @classmethod
    def for_order(
        cls,
        order: PurchaseOrder,
        *,
        source: str,
        user_id: str,
        event_time: AwareDatetime,
        ingested_at: AwareDatetime,
    ) -> "EventEnvelope":
        return cls(
            event_id=make_event_id(source, order.order_id),
            event_type=EventType.PURCHASE_RECORD,
            source=source,
            source_record_id=order.order_id,
            user_id=user_id,
            event_time=event_time,
            ingested_at=ingested_at,
            payload=order.model_dump(mode="json"),
        )

    def order(self) -> PurchaseOrder:
        if self.event_type is not EventType.PURCHASE_RECORD or self.payload is None:
            raise ValueError("only purchase records carry an order")
        return PurchaseOrder.model_validate(self.payload)
