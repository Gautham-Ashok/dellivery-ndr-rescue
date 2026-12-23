from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Numeric, String, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db.base import Base
from .common import PrimaryKey, RecordedAt, Timestamp, Timestamps

if TYPE_CHECKING:
    from .conversation import Conversation
    from .timeline import TimelineEvent


class Shipment(Timestamps, Base):
    __tablename__ = "shipments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "awb", name="uq_shipment_awb"),
        UniqueConstraint("tenant_id", "id", name="uq_shipment_tenant_id"),
        CheckConstraint("cod_amount >= 0 AND cod_amount <> 'NaN'", name="ck_shipment_amount"),
        CheckConstraint("payment_mode IN ('COD', 'PREPAID')", name="ck_shipment_payment"),
        CheckConstraint(
            "status IN ('open', 'scheduled', 'delivered', 'returned', 'closed')",
            name="ck_shipment_status",
        ),
    )

    id: Mapped[PrimaryKey]
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))
    awb: Mapped[str] = mapped_column(String(100))
    brand: Mapped[str] = mapped_column(String(120))
    payment_mode: Mapped[str] = mapped_column(String(16))
    cod_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(String(24), server_default="open")
    preferred_language: Mapped[str | None] = mapped_column(String(16))
    city: Mapped[str | None] = mapped_column(String(100))
    customer_fingerprint: Mapped[bytes | None]
    events: Mapped[list["NDREvent"]] = relationship(
        back_populates="shipment", passive_deletes="all", order_by="NDREvent.attempt_no"
    )
    timeline: Mapped[list["TimelineEvent"]] = relationship(
        order_by="(TimelineEvent.occurred_at, TimelineEvent.id)", passive_deletes="all"
    )


class NDREvent(Base):
    __tablename__ = "ndr_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "shipment_id"], ["shipments.tenant_id", "shipments.id"],
            ondelete="RESTRICT", name="fk_ndr_tenant_shipment",
        ),
        UniqueConstraint("tenant_id", "external_ndr_id", name="uq_ndr_external"),
        UniqueConstraint("shipment_id", "id", name="uq_ndr_shipment_id"),
        CheckConstraint("attempt_no > 0", name="ck_ndr_attempt"),
        CheckConstraint(
            "processing_status IN ('received', 'processing', 'processed', 'failed')",
            name="ck_ndr_processing",
        ),
    )

    id: Mapped[PrimaryKey]
    tenant_id: Mapped[UUID]
    shipment_id: Mapped[UUID]
    external_ndr_id: Mapped[str] = mapped_column(String(100))
    reason_code: Mapped[str] = mapped_column(String(64))
    attempt_no: Mapped[int]
    attempted_at: Mapped[Timestamp]
    ingested_at: Mapped[RecordedAt]
    processing_status: Mapped[str] = mapped_column(String(24), server_default="received")

    shipment: Mapped[Shipment] = relationship(back_populates="events")
    conversation: Mapped["Conversation | None"] = relationship(
        back_populates="ndr", passive_deletes="all"
    )


class OptOut(Base):
    __tablename__ = "opt_outs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "customer_fingerprint", name="uq_opt_out_identity"),
        ForeignKeyConstraint(
            ["tenant_id", "shipment_id"], ["shipments.tenant_id", "shipments.id"],
            ondelete="RESTRICT", name="fk_opt_out_tenant_shipment",
        ),
        CheckConstraint("octet_length(customer_fingerprint) = 32", name="ck_opt_out_size"),
        CheckConstraint("sync_status IN ('pending', 'synced', 'failed')", name="ck_opt_out_sync"),
        Index("ix_opt_out_shipment", "shipment_id"),
    )

    id: Mapped[PrimaryKey]
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))
    customer_fingerprint: Mapped[bytes]
    shipment_id: Mapped[UUID | None]
    opted_out_at: Mapped[RecordedAt]
    source: Mapped[str] = mapped_column(String(32))
    sync_status: Mapped[str] = mapped_column(String(16), server_default="pending")
