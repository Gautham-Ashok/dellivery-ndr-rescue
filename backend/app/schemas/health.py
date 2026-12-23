from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: Literal["dellivery-ndr-rescue"] = "dellivery-ndr-rescue"
    version: str


class ReadyResponse(BaseModel):
    status: Literal["ready"] = "ready"
    database: Literal["connected"] = "connected"


class UnavailableResponse(BaseModel):
    status: Literal["not_ready"] = "not_ready"
    database: Literal["unavailable"] = "unavailable"
