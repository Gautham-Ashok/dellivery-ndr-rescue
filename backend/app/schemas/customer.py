"""Public customer contracts. No arbitrary shipment or conversation identifiers."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Language = Literal["en", "hinglish", "hi", "ta"]
Reason = Literal["CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "FUTURE_DELIVERY_REQUESTED",
                 "CUSTOMER_REFUSED", "COD_NOT_READY"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, hide_input_in_errors=True)


class Start(Input):
    request_id: UUID
    previous: UUID | None = None
    reason: Reason
    language: Language


class Revision(Input):
    demo: UUID
    version: int = Field(gt=0)


class ChangeLanguage(Revision):
    language: Language


class Turn(Revision):
    client_id: UUID
    text: str | None = Field(None, min_length=1, max_length=1000, repr=False)
    choice: str | None = Field(None, min_length=1, max_length=32)

    @model_validator(mode="after")
    def one_message(self):
        if bool(self.text) == bool(self.choice):
            raise ValueError("Choose one input")
        return self


class Bubble(BaseModel):
    sequence: int
    sender: Literal["customer", "assistant", "human", "system"]
    language: Language
    text: str | None = None
    choice: str | None = None
    client_id: str | None = None
    at: datetime


class Summary(BaseModel):
    reference: str
    brand: str
    reason: Reason
    payment: Literal["COD", "PREPAID", "PREPAID_PENDING"]
    updated: datetime
    date: str | None = None
    slot: str | None = None
    address_hint: str | None = None


class Chat(Revision):
    language: Language
    status: Literal["active", "confirming", "processing", "review", "human", "opt_out",
                    "reattempt", "address_update", "rto", "prepaid", "close_politely", "failed"]
    human: bool
    handling: bool
    languages: list[str]
    ended: bool
    choices: list[str]
    proposal: Literal["reattempt", "address_update", "prepaid", "rto"] | None
    shipment: Summary
    messages: list[Bubble]
    payment_available: bool


class Session(BaseModel):
    demo: UUID | None
    state: Literal["active", "empty", "uncertain"]
