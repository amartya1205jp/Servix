"""Input model: mirrors schema/thread.schema.json (additionalProperties: false everywhere).

Size caps are a deliberate addition: the official schema does not bound sizes, but an unbounded
public endpoint would let one request burn the whole LLM quota.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

IST = timezone(timedelta(hours=5, minutes=30))

MAX_MESSAGES = 200
MAX_TEXT_CHARS = 4000


def _assume_ist(value: datetime) -> datetime:
    # The dataset always carries +05:30. A naive timestamp is interpreted as dealership local time
    # rather than rejected, because the official schema only requires RFC 3339-ish date-time.
    return value if value.tzinfo is not None else value.replace(tzinfo=IST)


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=64)
    channel: Literal["whatsapp", "sms"]
    sender: Literal["customer", "dealer"]
    phone: str = Field(max_length=32)
    ts: datetime
    type: Literal["text", "voice_note_transcript", "forwarded"]
    text: str = Field(max_length=MAX_TEXT_CHARS)

    @field_validator("ts")
    @classmethod
    def _ts_tz(cls, value: datetime) -> datetime:
        return _assume_ist(value)


class Thread(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    thread_id: str = Field(min_length=1, max_length=128)
    dealership: str = Field(max_length=200)
    now: datetime
    messages: list[Message] = Field(min_length=1, max_length=MAX_MESSAGES)

    @field_validator("now")
    @classmethod
    def _now_tz(cls, value: datetime) -> datetime:
        return _assume_ist(value)
