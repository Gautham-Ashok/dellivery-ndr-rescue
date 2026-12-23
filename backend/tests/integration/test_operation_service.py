"""Use PostgreSQL savepoints for service commits and a synthetic, in-memory TMS."""

import os
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.app.core.config import Settings
from backend.app.db.session import build_engine
from backend.app.models import Conversation, NDREvent, Operation, Shipment, Tenant, TimelineEvent
from backend.app.services.operations import Case, OperationService
from backend.tests.test_operations import BookingServer
from backend.tests.test_writes import BOOK, NOW, Clock, mock_client


@pytest.mark.skipif(os.getenv("RUN_POSTGRES_TESTS") != "1", reason="Requires PostgreSQL opt-in")
def test_postgres_lost_response_rollback():
    engine = build_engine(Settings())
    try:
        with engine.connect() as connection:
            outer = connection.begin()
            try:
                exercise_booking(sessionmaker(connection, join_transaction_mode="create_savepoint"))
            finally:
                outer.rollback()
    finally:
        engine.dispose()


def exercise_booking(sessions):
    clock = Clock()
    server = BookingServer()
    settings = Settings(_env_file=None, payload_encryption_key=Fernet.generate_key().decode())
    with mock_client(server, clock, key=uuid4().hex) as client:
        with sessions.begin() as db:
            tenant = Tenant(tenant_code=client.tenant_code)
            db.add(tenant)
            db.flush()
            parcel = Shipment(tenant_id=tenant.id, awb="unit-awb", brand="Test",
                              payment_mode="COD", cod_amount=10)
            db.add(parcel)
            db.flush()
            ndr = NDREvent(shipment_id=parcel.id, tenant_id=tenant.id, external_ndr_id="unit",
                           attempt_no=1, attempted_at=NOW, reason_code="TEST")
            db.add(ndr)
            db.flush()
            chat = Conversation(shipment_id=parcel.id, ndr_id=ndr.id)
            db.add(chat)
            db.flush()
            case = Case(tenant.id, parcel.id, chat.id)

        service = OperationService(sessions, client, settings, clock)
        proposal = service.propose(case, BOOK)
        identifier = service.confirm(case, proposal, BOOK, confirmed=True)
        assert service.execute(case, identifier) == "succeeded"
        assert service.confirm(case, proposal, BOOK, confirmed=True) == identifier
        with sessions() as db:
            op = db.scalars(select(Operation).filter_by(conversation_id=case.conversation_id)).one()
            assert op.status == "succeeded"
            events = db.scalars(select(TimelineEvent.event_type).filter_by(operation_id=identifier)).all()
            assert events.count("write_attempted") == 2
            assert events.count("write_succeeded") == 1
            assert len(server.bookings) == 1 and server.requests[0] == server.requests[1]
