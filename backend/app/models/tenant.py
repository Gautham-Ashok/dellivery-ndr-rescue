from uuid import UUID

from sqlalchemy import JSON, CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db.base import Base
from .common import PrimaryKey, Timestamp, Timestamps


class Tenant(Timestamps, Base):
    __tablename__ = "tenants"

    id: Mapped[PrimaryKey]
    tenant_code: Mapped[str] = mapped_column(String(80), unique=True)
    display_name: Mapped[str | None] = mapped_column(String(120))
    credential_ciphertext: Mapped[bytes | None]
    credential_expires_at: Mapped[Timestamp | None] = mapped_column(index=True)
    brands: Mapped[list["BrandConfig"]] = relationship(passive_deletes="all")


class BrandConfig(Timestamps, Base):
    __tablename__ = "brand_configs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "brand", name="uq_brand_per_tenant"),
        CheckConstraint("reminder_delay_minutes >= 0", name="ck_brand_reminder"),
    )

    id: Mapped[PrimaryKey]
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))
    brand: Mapped[str] = mapped_column(String(120))
    tone: Mapped[str] = mapped_column(String(40))
    allowed_actions: Mapped[list[str]] = mapped_column(ARRAY(String(40)).with_variant(JSON, "sqlite"))
    supported_languages: Mapped[list[str]] = mapped_column(ARRAY(String(16)).with_variant(JSON, "sqlite"))
    reminder_delay_minutes: Mapped[int | None]
