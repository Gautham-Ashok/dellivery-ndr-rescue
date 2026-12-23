"""Read one open sandbox NDR, verify duplicate intake, roll back every local row."""

import logging
import sys

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.app.core.config import Settings
from backend.app.db.session import build_engine
from backend.app.integrations.tms import TMSClient
from backend.app.models import Conversation, NDREvent, Shipment, Tenant, TimelineEvent
from backend.app.services.ingestion import IngestionService
from scripts.verify_durable import create_verification_schema


def check(condition):
    if not condition:
        raise RuntimeError("Verification incomplete")


def verify(sessions, settings):
    intake = IngestionService(sessions, settings)
    key = intake.key()
    with TMSClient(settings=settings, api_key=key) as client:
        event = client.list_ndr_events(per_page=1).data[0]
        code = client.tenant_code
    with sessions() as db:
        check(db.scalar(select(Tenant.id).filter_by(tenant_code=code)) is None)
    first = intake.ingest_by_awb(event.awb, key)
    again = intake.ingest_by_awb(event.awb, key)
    check(first.created and not again.created and first.case == again.case)
    with sessions() as db:
        tenant = db.scalars(select(Tenant).filter_by(tenant_code=code)).one()
        parcel = db.scalars(select(Shipment).filter_by(tenant_id=tenant.id)).one()
        ndr = db.scalars(select(NDREvent).filter_by(tenant_id=tenant.id)).one()
        chat = db.scalars(select(Conversation).filter_by(ndr_id=ndr.id)).one()
        check(tenant.id == first.case.tenant_id and parcel.awb == event.awb)
        check(tenant.credential_ciphertext and ndr.external_ndr_id == event.ndr_id)
        check(tenant.credential_ciphertext != key.get_secret_value().encode())
        check(chat.id == first.case.conversation_id and not chat.messages and not chat.first_contact_at)
        rows = db.scalars(select(TimelineEvent).filter_by(conversation_id=chat.id)).all()
        stages = {row.event_type for row in rows}
        check(len(rows) == len(stages) and len(rows) in (3, 4))
        check(all(row.sanitized_summary == row.event_type.replace("_", " ").capitalize()
                  for row in rows))
        values = [getattr(item, col.name) for item in [tenant, parcel, ndr, chat, *rows]
                  for col in item.__table__.columns]
        sensitive = [key, event.customer.name, event.customer.phone, event.address.line1,
                     event.address.landmark, event.courier_remark]
        check(not any(secret.get_secret_value() in value for secret in sensitive
                      if secret and secret.get_secret_value() for value in values if isinstance(value, str)))
        check(parcel.city is None and len(parcel.customer_fingerprint or b"") == 32)
        print("One tenant, shipment, event and conversation. Unique safe timeline rows:", len(rows))
    check(intake.identity.for_conversation(first.case.conversation_id) == key)


def main():
    if sys.argv[1:] != ["--live"]:
        return 2
    logging.disable(logging.CRITICAL)
    settings = Settings()
    if not settings.identity_hmac_key:
        print("Pending identity configuration")
        return 2
    engine = build_engine(settings)
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            try:
                create_verification_schema(conn)
                verify(sessionmaker(conn, join_transaction_mode="create_savepoint"), settings)
            finally:
                outer.rollback()
    finally:
        engine.dispose()
    print("Rollback complete")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print("Verification incomplete")
        sys.exit(1)
