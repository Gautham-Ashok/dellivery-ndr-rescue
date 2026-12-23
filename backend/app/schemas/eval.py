"""Only the fields required by the competition cross the HTTP boundary."""

import re

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


class EvalInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, strict=True)


class StartRequest(EvalInput):
    awb: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$", repr=False)
    tms_api_key: SecretStr = Field(repr=False)

    @field_validator("tms_api_key")
    @classmethod
    def validate_key(cls, value):
        if not re.fullmatch(r"[!-~]{1,4096}", value.get_secret_value()):
            raise ValueError("Invalid credential format")
        return value


class MessageRequest(EvalInput):
    text: str = Field(min_length=1, max_length=4096, repr=False)

    @field_validator("text")
    @classmethod
    def validate_text(cls, value):
        if not value.strip() or "\x00" in value or re.search(r"[\ud800-\udfff]", value):
            raise ValueError("Invalid message")
        return value


class Reply(BaseModel):
    text: str = Field(repr=False)


class TurnResponse(BaseModel):
    messages: list[Reply]


class StartResponse(TurnResponse):
    conversation_id: str = Field(repr=False)
