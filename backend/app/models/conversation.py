from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Numeric, String, UniqueConstraint,
    text, false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db.base import Base
from .common import PrimaryKey, RecordedAt, Timestamp, Timestamps

if TYPE_CHECKING:
    from .shipment import NDREvent


class Conversation(Timestamps, Base):
    __tablename__ = "conversations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shipment_id", "ndr_id"], ["ndr_events.shipment_id", "ndr_events.id"],
            ondelete="RESTRICT", name="fk_conversation_shipment_ndr",
        ),
        UniqueConstraint("shipment_id", "id", name="uq_conversation_shipment_id"),
        CheckConstraint("owner IN ('agent', 'human')", name="ck_conversation_owner"),
        CheckConstraint(
            "state IN ('open', 'awaiting_reply', 'awaiting_confirmation', 'handed_off', 'resolved')",
            name="ck_conversation_state",
        ),
        CheckConstraint("version > 0", name="ck_conversation_version"),
        CheckConstraint(
            "resolution_outcome IN ('reattempt','address_update','prepaid','rto','no_reply',"
            "'close_politely','redirect','no_promise','opt_out')", name="ck_conversation_outcome",
        ),
        Index(
            "ix_conversation_reminder", "reminder_due_at",
            postgresql_where=text(
                "reminder_due_at IS NOT NULL AND reminder_sent_at IS NULL "
                "AND resolved_at IS NULL AND owner = 'agent'"
            ),
        ),
    )

    id: Mapped[PrimaryKey]
    shipment_id: Mapped[UUID]
    ndr_id: Mapped[UUID] = mapped_column(unique=True)
    language: Mapped[str | None] = mapped_column(String(16))
    state: Mapped[str] = mapped_column(String(32), server_default="open")
    owner: Mapped[str] = mapped_column(String(16), server_default="agent")
    proposed_action: Mapped[str | None] = mapped_column(String(40))
    pending_confirmation_id: Mapped[UUID | None]
    pending_payload_ciphertext: Mapped[bytes | None]
    first_contact_at: Mapped[Timestamp | None]
    first_response_at: Mapped[Timestamp | None]
    last_activity_at: Mapped[RecordedAt]
    reminder_due_at: Mapped[Timestamp | None]
    reminder_sent_at: Mapped[Timestamp | None]
    handed_off_at: Mapped[Timestamp | None]
    resolved_at: Mapped[Timestamp | None]
    resolution_outcome: Mapped[str | None] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(server_default="1")
    __mapper_args__ = {"version_id_col": version}

    ndr: Mapped["NDREvent"] = relationship(back_populates="conversation")
    messages: Mapped[list["Message"]] = relationship(
        order_by="Message.sequence_no", passive_deletes="all"
    )
    operations: Mapped[list["Operation"]] = relationship(passive_deletes="all")


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("conversation_id", "sequence_no", name="uq_message_sequence"),
        UniqueConstraint("conversation_id", "external_message_id", name="uq_message_external"),
        CheckConstraint("sequence_no > 0", name="ck_message_sequence"),
        CheckConstraint("sender IN ('customer','assistant','human','system')", name="ck_message_sender"),
        CheckConstraint("input_tokens >= 0 AND output_tokens >= 0", name="ck_message_tokens"),
        CheckConstraint("cost_inr >= 0 AND cost_inr <> 'NaN'", name="ck_message_cost"),
    )

    id: Mapped[PrimaryKey]
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id", ondelete="RESTRICT"))
    sequence_no: Mapped[int]
    sender: Mapped[str] = mapped_column(String(16))
    masked_text: Mapped[str]
    language: Mapped[str | None] = mapped_column(String(16))
    sent_at: Mapped[RecordedAt]
    external_message_id: Mapped[str | None] = mapped_column(String(120))
    model_name: Mapped[str | None] = mapped_column(String(80))
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    cost_inr: Mapped[Decimal | None] = mapped_column(Numeric(14, 6))


class Operation(Timestamps, Base):
    __tablename__ = "operations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shipment_id", "conversation_id"], ["conversations.shipment_id", "conversations.id"],
            name="fk_operation_shipment_conversation", ondelete="RESTRICT",
        ),
        UniqueConstraint("conversation_id", "confirmation_id", name="uq_operation_confirmation"),
        UniqueConstraint("shipment_id", "conversation_id", "id", name="uq_operation_context"),
        CheckConstraint("attempt_count >= 0", name="ck_operation_attempts"),
        CheckConstraint(
            "status IN ('pending','processing','succeeded','failed','pending_reconciliation')",
            name="ck_operation_status",
        ),
        CheckConstraint(
            "error_category IN ('timeout','network','rate_limit','validation','auth',"
            "'server','conflict','unknown')", name="ck_operation_error",
        ),
        Index("ix_operation_retry", "status", "next_retry_at"),
    )

    id: Mapped[PrimaryKey]
    shipment_id: Mapped[UUID]
    conversation_id: Mapped[UUID]
    action_type: Mapped[str] = mapped_column(String(40))
    confirmation_id: Mapped[UUID]
    idempotency_key: Mapped[UUID] = mapped_column(unique=True)
    confirmed_payload_ciphertext: Mapped[bytes | None]
    status: Mapped[str] = mapped_column(String(32), server_default="pending")
    attempt_count: Mapped[int] = mapped_column(server_default="0")
    review_required: Mapped[bool] = mapped_column(server_default=false())
    next_retry_at: Mapped[Timestamp | None]
    error_category: Mapped[str | None] = mapped_column(String(32))
    completed_at: Mapped[Timestamp | None]
