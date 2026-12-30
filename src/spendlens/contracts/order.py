"""One purchase, in the same shape whatever the source: an app order, a bill or a receipt."""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Money is a Decimal with 2 places, never a float, so 0.1 + 0.2 is exactly 0.3.
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
# Bills often round the final amount to the nearest rupee, by up to ₹1 either way.
RoundOff = Annotated[Decimal, Field(ge=-1, le=1, decimal_places=2)]
CENT = Decimal("0.01")
ZERO = Decimal("0.00")


class Channel(StrEnum):
    GROCERY_APP = "grocery_app"
    FOOD_DELIVERY = "food_delivery"
    ONLINE_SHOPPING = "online_shopping"
    STORE = "store"
    BILL = "bill"
    SUBSCRIPTION = "subscription"
    RESTAURANT = "restaurant"
    OTHER = "other"


class FeeType(StrEnum):
    DELIVERY = "delivery"
    SMALL_CART = "small_cart"
    HANDLING = "handling"
    PLATFORM = "platform"
    PACKAGING = "packaging"
    SURGE = "surge"
    TIP = "tip"


class OrderLine(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    quantity: Decimal = Field(gt=0)
    unit_price: Money
    line_total: Money

    @model_validator(mode="after")
    def _line_total_matches(self) -> "OrderLine":
        expected = (self.quantity * self.unit_price).quantize(CENT)
        if expected != self.line_total:
            raise ValueError(f"line_total {self.line_total} != quantity x unit_price {expected}")
        return self


class Fee(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: FeeType
    amount: Money


class PurchaseOrder(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    order_id: str = Field(min_length=1)
    merchant: str = Field(min_length=1)
    channel: Channel
    order_date: date
    currency: Literal["INR"] = "INR"
    lines: list[OrderLine] = Field(min_length=1)
    fees: list[Fee] = Field(default_factory=list)
    discount: Money = ZERO
    taxes: Money = ZERO
    round_off: RoundOff = ZERO
    item_total: Money
    total: Money

    @property
    def fees_total(self) -> Decimal:
        return sum((fee.amount for fee in self.fees), ZERO)

    @model_validator(mode="after")
    def _totals_add_up(self) -> "PurchaseOrder":
        lines_sum = sum((line.line_total for line in self.lines), ZERO)
        if lines_sum != self.item_total:
            raise ValueError(f"item_total {self.item_total} != sum of lines {lines_sum}")
        expected = self.item_total + self.fees_total + self.taxes - self.discount + self.round_off
        if expected != self.total:
            raise ValueError(
                f"total {self.total} != items + fees + taxes - discount + round_off {expected}"
            )
        return self
