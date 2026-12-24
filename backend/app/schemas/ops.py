"""Operations contracts. No shipment numbers, credentials or message bodies in query strings."""
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, SecretStr

from .customer import Input, Language


class Login(Input):
    mode: Literal["demo", "operator"]
    password: SecretStr | None = None


class Access(BaseModel):
    mode: Literal["demo", "operator"]


class Period(Input):
    start: date | None = None
    end: date | None = None


class Search(Period):
    page: int = Field(1, ge=1, le=100000)
    size: int = Field(15, ge=1, le=50)
    sort: Literal["recent", "oldest", "failure"] = "recent"
    search: str = Field("", max_length=100)
    brand: str = Field("", max_length=120)
    reason: str = Field("", max_length=64)
    payment: str = Field("", max_length=16)
    language: str = Field("", max_length=16)
    owner: Literal["", "human", "agent"] = ""
    status: Literal["", "open", "resolved", "awaiting_confirmation", "waiting", "handling"] = ""
    queue: Literal["shipments", "conversations", "review"] = "shipments"


class CaseRow(BaseModel):
    id: UUID
    reference: str
    brand: str
    payment: str
    language: str | None
    reason: str
    owner: str | None
    state: str | None
    outcome: str | None
    updated: datetime
    preview: str | None
    issue: str | None
    since: datetime | None
    operation: str | None
    error: str | None


class Page(BaseModel):
    items: list[CaseRow]
    total: int


class Overview(BaseModel):
    total: int
    contacted: int
    replied: int
    resolved: int
    rescued: int
    human: int
    waiting: int
    ever_human: int
    chats: int
    median_minutes: float | None
    rescue_rate: float | None
    ai_calls: int | None
    ai_inr: float | None
    cost_per_rescue: float | None
    reasons: dict[str, int]
    languages: dict[str, int]
    outcomes: dict[str, int]
    corrections: dict[str, int]
    attention: Page
    recent: Page


class Entry(BaseModel):
    at: datetime
    label: str
    detail: str = ""


class Detail(CaseRow):
    version: int | None
    blocked: bool
    history: list[Entry]
    timeline: list[Entry]
    suggestions: list[str]


class Revision(Input):
    version: int = Field(gt=0)


class Reply(Revision):
    client_id: UUID
    text: str = Field(min_length=1, max_length=300, repr=False)


class Brand(Input):
    brand: str = Field(min_length=1, max_length=120)
    tone: Literal["neutral", "warm", "formal"]
    languages: list[Language] = Field(min_length=1, max_length=4)
    actions: list[Literal["reattempt", "address_update", "prepaid", "rto"]] = Field(max_length=4)
    reminder: int = Field(ge=1, le=1440)
