"""Bind encrypted TMS credentials to a validated tenant and enforce expiry."""

from datetime import timedelta

from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from ..core.identity import IdentityError, tenant_code
from ..models import Conversation, Shipment, Tenant
from .protection import PayloadProtection


class IdentityService:
    def __init__(self, sessions, settings, clock):
        self.sessions = sessions
        self.settings = settings
        self.clock = clock
        self.protection = PayloadProtection(settings)

    def bind_validated(self, db, code, key: SecretStr):
        """Called after authenticated reads. Serialize short intake transactions per tenant."""
        raw = key.get_secret_value()
        if tenant_code(self.settings, raw) != code:
            raise IdentityError("tenant_mismatch")
        db.execute(insert(Tenant).values(tenant_code=code).on_conflict_do_nothing(
            index_elements=[Tenant.tenant_code]))
        row = db.scalar(select(Tenant).filter_by(tenant_code=code).with_for_update())
        row.credential_ciphertext = self.protection.seal("credential/" + code, raw.encode())
        row.credential_expires_at = self.clock() + timedelta(hours=self.settings.credential_retention_hours)
        return row

    def purge_expired(self):
        with self.sessions.begin() as db:
            db.execute(update(Tenant).where(Tenant.credential_expires_at <= self.clock())
                       .values(credential_ciphertext=None, credential_expires_at=None))

    def for_conversation(self, conversation_id, *, expected_tenant=None) -> SecretStr:
        """Internal use after authenticating the caller, never return this from a route."""
        with self.sessions.begin() as db:
            row = db.scalar(select(Tenant).join(Shipment, Shipment.tenant_id == Tenant.id)
                            .join(Conversation, Conversation.shipment_id == Shipment.id)
                            .where(Conversation.id == conversation_id))
            if (not row or (expected_tenant is not None and row.id != expected_tenant)
                    or not row.credential_expires_at or row.credential_expires_at <= self.clock()):
                raise IdentityError("credential_unavailable")
            raw = self.protection.open("credential/" + row.tenant_code, row.credential_ciphertext)
            key = raw.decode("ascii")
            if tenant_code(self.settings, key) != row.tenant_code:
                raise IdentityError("tenant_mismatch")
            return SecretStr(key)

    def credential(self, tenant_id, conversation_id) -> SecretStr:
        return self.for_conversation(conversation_id, expected_tenant=tenant_id)
