"""Shared column definitions for the nine domain tables."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID, uuid4

from sqlalchemy import DateTime, TypeDecorator, func
from sqlalchemy.orm import Mapped, mapped_column


class UTCDateTime(TypeDecorator[datetime]):
    """Store instants as timestamptz and normalize reads regardless of session zone."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.utcoffset() is None:
            raise ValueError("A timezone-aware timestamp is required")
        return value.astimezone(UTC)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        # SQLite drops the offset on our already normalized UTC test values.
        if value.tzinfo is None and dialect.name == "sqlite":
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


PrimaryKey = Annotated[UUID, mapped_column(primary_key=True, default=uuid4)]
Timestamp = Annotated[datetime, mapped_column(UTCDateTime())]
RecordedAt = Annotated[datetime, mapped_column(UTCDateTime(), server_default=func.now())]


class Timestamps:
    created_at: Mapped[RecordedAt]
    updated_at: Mapped[RecordedAt] = mapped_column(onupdate=func.now())
