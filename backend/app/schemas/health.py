from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: Literal["dellivery-ndr-rescue"] = "dellivery-ndr-rescue"
    version: str
