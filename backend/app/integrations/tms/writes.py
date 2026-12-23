"""Immutable wire requests and evidence checks for the five permitted actions."""

from datetime import date, datetime, timedelta
from typing import ClassVar, Literal
from zoneinfo import ZoneInfo

from pydantic import ConfigDict, Field, SecretStr, StrictBool, field_validator

from .exceptions import InvalidRequestError
from .schemas import Identifier, NextAttempt, ShipmentAddress, ShipmentDetails, WireModel

IST = ZoneInfo("Asia/Kolkata")


class Write(WireModel):
    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)
    action: ClassVar[str]
    endpoint: ClassVar[str]
    event: ClassVar[str]


class Reattempt(Write):
    action = endpoint = "reattempt"
    event = "REATTEMPT_SCHEDULED"
    date: date
    slot: Literal["morning", "afternoon", "evening"]
    note: str = Field(max_length=240)

    @field_validator("date", mode="before")
    @classmethod
    def calendar_date(cls, value):
        if type(value) is date:
            return value
        if isinstance(value, str) and len(value) == 10 and value[4] == value[7] == "-":
            return date.fromisoformat(value)
        raise ValueError("Expected an ISO calendar date")


class AddressUpdate(Write):
    action = "address_update"
    endpoint = "address"
    event = "ADDRESS_UPDATED"
    line1: str = Field(min_length=3, max_length=240)
    landmark: str = Field(min_length=2, max_length=120)
    city: str = Field(min_length=2, max_length=100)
    pincode: str = Field(pattern=r"^[0-9]{6}$")

    @field_validator("line1")
    @classmethod
    def house_or_flat(cls, value):
        if not any(c.isdigit() for c in value) or not any(c.isalpha() for c in value):
            raise ValueError("Provide house or flat and street information")
        return value

    @field_validator("landmark", "city")
    @classmethod
    def descriptive_text(cls, value):
        if not any(c.isalpha() for c in value):
            raise ValueError("Descriptive text required")
        return value


class Prepaid(Write):
    action = "prepaid"
    endpoint = "payment-mode"
    event = "PAYMENT_LINK_SENT"
    mode: Literal["prepaid"] = "prepaid"


class RTO(Write):
    action = endpoint = "rto"
    event = "RTO_CONFIRMED"
    reason: Literal["Customer confirmed refusal", "Customer confirmed order not placed"]


class OptOutRequest(Write):
    action = "opt_out"
    endpoint = "opt-out"
    event = "CUSTOMER_OPTED_OUT"


ACTIONS = {cls.action: cls for cls in (Reattempt, AddressUpdate, Prepaid, RTO, OptOutRequest)}


def validate_proposal(request: Write, now: datetime) -> None:
    if type(request) not in ACTIONS.values():
        raise InvalidRequestError()
    # Pydantic's model_copy(update=...) can bypass field validators.
    try:
        if type(request).model_validate(request.model_dump()) != request:
            raise InvalidRequestError()
    except ValueError:
        raise InvalidRequestError() from None
    if isinstance(request, Reattempt):
        if now.utcoffset() is None:
            raise InvalidRequestError()
        today = now.astimezone(IST).date()
        if request.date.weekday() == 6 or not today <= request.date <= today + timedelta(days=3):
            raise InvalidRequestError()


def validate_action(request: Write, now: datetime, *, confirmed: bool) -> None:
    validate_proposal(request, now)
    if not isinstance(request, OptOutRequest) and confirmed is not True:
        raise InvalidRequestError()


class WriteResult(WireModel):
    awb: Identifier
    status: Identifier
    next_attempt: NextAttempt | None
    address: ShipmentAddress
    payment_mode: Identifier
    payment_link: SecretStr | None
    opted_out: StrictBool


def matches(request: Write, result: WriteResult | ShipmentDetails) -> bool:
    if isinstance(request, Reattempt):
        slot = result.next_attempt
        return (result.status == request.event and slot is not None
                and slot.date == request.date.isoformat() and slot.slot == request.slot)
    if isinstance(request, AddressUpdate):
        address = result.address
        return (address.line1 == SecretStr(request.line1)
                and address.landmark == SecretStr(request.landmark)
                and address.city == SecretStr(request.city) and address.pincode == request.pincode)
    if isinstance(request, Prepaid):
        return result.payment_mode in ("PREPAID_PENDING", "PREPAID")
    if isinstance(request, RTO):
        return result.status == request.event
    return isinstance(request, OptOutRequest) and result.opted_out


def reconciled(request: Write, before: ShipmentDetails | None, after: ShipmentDetails) -> bool:
    # A pre-existing matching status or an unrelated historic event proves nothing.
    if not before or before.awb != after.awb or matches(request, before) or not matches(request, after):
        return False
    return (len(after.timeline) == len(before.timeline) + 1
            and after.timeline[:-1] == before.timeline
            and after.timeline[-1].event == request.event)
