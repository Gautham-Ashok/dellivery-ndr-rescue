"""Wire models only. Do not persist, log or forward the source payloads."""

from decimal import Decimal
from typing import Annotated

from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, Field, SecretStr, StrictBool, StringConstraints,
)

Identifier = Annotated[str, StringConstraints(min_length=1, max_length=120)]
Positive = Annotated[int, Field(strict=True, gt=0)]
Money = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]


class WireModel(BaseModel):
    model_config = ConfigDict(extra="ignore", hide_input_in_errors=True)

    def __repr_args__(self):
        # Both str(model) and repr(model) must omit all values, including nested data.
        return ()


class Customer(WireModel):
    name: SecretStr
    phone: SecretStr | None = None
    preferred_language: str | None = None


class ShipmentAddress(WireModel):
    city: SecretStr
    pincode: str = Field(pattern=r"^[0-9]{6}$")
    line1: SecretStr | None = None
    landmark: SecretStr | None = None


class ShipmentItem(WireModel):
    sku: SecretStr
    name: SecretStr
    qty: Positive


class NDREvent(WireModel):
    ndr_id: Identifier
    awb: Identifier
    brand: Identifier
    reason_code: Identifier
    courier_remark: SecretStr | None = None
    attempt_no: Positive
    attempted_at: AwareDatetime
    payment_mode: Identifier
    cod_amount: Money
    customer: Customer
    address: ShipmentAddress
    items: list[ShipmentItem]
    status: str | None = None


class NDRPage(WireModel):
    data: list[NDREvent]
    page: Positive
    per_page: Positive
    total: int = Field(strict=True, ge=0)
    next_page: Positive | None


class TimelineEntry(WireModel):
    at: AwareDatetime
    event: Identifier
    detail: SecretStr | None = None


class NextAttempt(WireModel):
    date: str | None = None
    slot: str | None = None


class ShipmentDetails(WireModel):
    payment_link: SecretStr | None = None
    awb: Identifier
    brand: Identifier
    status: Identifier
    payment_mode: Identifier
    cod_amount: Money
    address: ShipmentAddress
    next_attempt: NextAttempt | None = None
    opted_out: StrictBool
    timeline: list[TimelineEntry]


class PincodeResult(WireModel):
    pincode: str = Field(pattern=r"^[0-9]{6}$")
    valid: StrictBool
    serviceable: StrictBool

    @property
    def can_deliver(self) -> bool:
        return self.valid and self.serviceable
