from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base
from .common import PrimaryKey, RecordedAt


class TimelineEvent(Base):
    __tablename__ = "timeline_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shipment_id", "conversation_id"], ["conversations.shipment_id", "conversations.id"],
            name="fk_timeline_conversation", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["shipment_id", "conversation_id", "operation_id"],
            ["operations.shipment_id", "operations.conversation_id", "operations.id"],
            name="fk_timeline_operation", ondelete="RESTRICT",
        ),
        CheckConstraint(
            "operation_id IS NULL OR conversation_id IS NOT NULL", name="ck_timeline_context"
        ),
        CheckConstraint("attempt_no > 0", name="ck_timeline_attempt"),
        Index("ix_timeline_order", "shipment_id", "occurred_at", "id"),
    )

    id: Mapped[PrimaryKey]
    shipment_id: Mapped[UUID] = mapped_column(ForeignKey("shipments.id", ondelete="RESTRICT"))
    conversation_id: Mapped[UUID | None]
    operation_id: Mapped[UUID | None]
    event_type: Mapped[str] = mapped_column(String(48))
    sanitized_summary: Mapped[str] = mapped_column(String(240))
    # Typed audit metadata avoids an unrestricted JSON payload.
    attempt_no: Mapped[int | None]
    occurred_at: Mapped[RecordedAt]
