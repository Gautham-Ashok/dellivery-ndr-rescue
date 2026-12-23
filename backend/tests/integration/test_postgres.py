"""Opt-in tests against the migrated PostgreSQL schema. No commits or deletes."""

import os
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from backend.app.core.config import Settings
from backend.app.db.session import build_engine
from backend.app.models import (
    BrandConfig, Conversation, Message, NDREvent, Operation, OptOut,
    Shipment, Tenant, TimelineEvent,
)

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_POSTGRES_TESTS") != "1", reason="Requires explicit PostgreSQL opt-in"
)
LOCAL_TIME = datetime(2026, 1, 2, 9, tzinfo=timezone(timedelta(hours=5, minutes=30)))


@pytest.fixture(scope="module")
def connection():
    engine = build_engine(Settings())
    try:
        with engine.connect() as conn:
            transaction = conn.begin()
            try:
                yield conn
            finally:
                transaction.rollback()
    finally:
        engine.dispose()


@pytest.fixture
def db(connection):
    # Each test gets a savepoint within the outer rollback-only transaction.
    with Session(connection, join_transaction_mode="create_savepoint") as session:
        yield session


def insert(db, row):
    db.add(row)
    db.flush()
    return row


def rejected(db, row, state):
    with pytest.raises(IntegrityError) as error:
        insert(db, row)
    assert error.value.orig.sqlstate == state


def tenant(db):
    return insert(db, Tenant(tenant_code=uuid4().hex))


def shipment(tenant_id, amount="10.50"):
    return Shipment(tenant_id=tenant_id, awb="synthetic", brand="Test",
                    payment_mode="COD", cod_amount=Decimal(amount))


def ndr(parcel, attempt=1):
    return NDREvent(tenant_id=parcel.tenant_id, shipment_id=parcel.id,
                    external_ndr_id=f"event-{attempt}", reason_code="TEST",
                    attempt_no=attempt, attempted_at=LOCAL_TIME)


def operation(chat):
    return Operation(shipment_id=chat.shipment_id, conversation_id=chat.id,
                     action_type="reattempt", confirmation_id=uuid4(), idempotency_key=uuid4())


@pytest.fixture
def parcel(db):
    return insert(db, shipment(tenant(db).id))


@pytest.fixture
def chat(db, parcel):
    event = insert(db, ndr(parcel))
    return insert(db, Conversation(ndr_id=event.id, shipment_id=parcel.id))


def test_multiple_attempts_and_utc(db, parcel):
    insert(db, ndr(parcel, 2))
    insert(db, ndr(parcel))
    db.expire_all()
    assert [e.attempt_no for e in parcel.events] == [1, 2]
    assert parcel.events[0].attempted_at == LOCAL_TIME.astimezone(UTC)
    assert parcel.events[0].attempted_at.tzinfo is UTC
    assert parcel.created_at.tzinfo is UTC


def test_duplicate_awb(db, parcel):
    rejected(db, shipment(parcel.tenant_id), "23505")


def test_same_awb_different_tenant(db, parcel):
    other = insert(db, shipment(tenant(db).id))
    assert other.awb == parcel.awb and other.id != parcel.id


def test_duplicate_brand(db, parcel):
    fields = dict(tenant_id=parcel.tenant_id, brand="Test", tone="neutral",
                  allowed_actions=["reattempt"], supported_languages=["hi", "ta"])
    insert(db, BrandConfig(**fields))
    rejected(db, BrandConfig(**fields), "23505")


def test_duplicate_ndr(db, parcel):
    insert(db, ndr(parcel))
    rejected(db, ndr(parcel), "23505")


def test_duplicate_conversation(db, chat):
    rejected(db, Conversation(shipment_id=chat.shipment_id, ndr_id=chat.ndr_id), "23505")


@pytest.mark.parametrize("field", ["confirmation_id", "idempotency_key"])
def test_duplicate_operation_identity(db, chat, field):
    original = insert(db, operation(chat))
    repeated = operation(chat)
    setattr(repeated, field, getattr(original, field))
    rejected(db, repeated, "23505")


def test_new_confirmation_and_retry(db, chat):
    first = insert(db, operation(chat))
    insert(db, operation(chat))
    first.attempt_count = 1
    first.status = "pending_reconciliation"
    db.flush()
    db.expire_all()
    assert len(chat.operations) == 2
    assert first.attempt_count == 1


@pytest.mark.parametrize("field", ["confirmed_payload_ciphertext", "idempotency_key"])
def test_immutable_confirmation(db, chat, field):
    row = insert(db, operation(chat))
    setattr(row, field, b"synthetic" if field == "confirmed_payload_ciphertext" else uuid4())
    with pytest.raises(IntegrityError) as error:
        db.flush()
    assert error.value.orig.sqlstate == "23514"


def test_opt_out_spans_shipments_but_is_tenant_scoped(db, parcel):
    fields = dict(customer_fingerprint=b"x" * 32, source="test")
    insert(db, OptOut(tenant_id=parcel.tenant_id, shipment_id=parcel.id, **fields))
    insert(db, OptOut(tenant_id=tenant(db).id, **fields))
    second = shipment(parcel.tenant_id)
    second.awb = "second"
    insert(db, second)
    rejected(db, OptOut(tenant_id=parcel.tenant_id, shipment_id=second.id, **fields), "23505")


def test_missing_tenant(db):
    rejected(db, shipment(uuid4()), "23503")


def test_cross_tenant_ndr(db, parcel):
    row = ndr(parcel)
    row.tenant_id = tenant(db).id
    rejected(db, row, "23503")


def test_cross_tenant_opt_out(db, parcel):
    rejected(db, OptOut(tenant_id=tenant(db).id, shipment_id=parcel.id,
                        customer_fingerprint=b"x" * 32, source="test"), "23503")


def test_cross_shipment_operation(db, chat):
    row = operation(chat)
    row.shipment_id = insert(db, shipment(tenant(db).id)).id
    rejected(db, row, "23503")


def test_mismatched_timeline_operation(db, parcel, chat):
    op = insert(db, operation(chat))
    second = insert(db, ndr(parcel, 2))
    other = insert(db, Conversation(ndr_id=second.id, shipment_id=parcel.id))
    rejected(db, TimelineEvent(shipment_id=parcel.id, conversation_id=other.id,
                               operation_id=op.id, event_type="test", sanitized_summary="test"), "23503")


def test_negative_retry(db, chat):
    row = operation(chat)
    row.attempt_count = -1
    rejected(db, row, "23514")


def test_negative_amount(db):
    rejected(db, shipment(tenant(db).id, "-0.01"), "23514")


def test_human_ownership_and_reminders(db, chat):
    chat.owner = "human"
    chat.reminder_due_at = LOCAL_TIME
    chat.reminder_sent_at = LOCAL_TIME + timedelta(minutes=1)
    chat.handed_off_at = LOCAL_TIME + timedelta(minutes=10)
    chat.pending_confirmation_id = uuid4()
    db.flush()
    db.refresh(chat)
    assert chat.owner == "human" and chat.version == 2
    assert chat.pending_confirmation_id is not None
    assert chat.reminder_due_at < chat.reminder_sent_at < chat.handed_off_at
    assert chat.reminder_due_at.tzinfo is UTC


def test_stale_confirmation_update(db, chat):
    # Simulate another writer winning the version check.
    db.execute(update(Conversation).where(Conversation.id == chat.id)
               .values(version=chat.version + 1).execution_options(synchronize_session=False))
    chat.owner = "human"
    with pytest.raises(StaleDataError):
        db.flush()


def test_message_and_timeline_order(db, chat, parcel):
    for number in (2, 1):
        insert(db, Message(conversation_id=chat.id, sequence_no=number, sender="system",
                           masked_text="test", sent_at=LOCAL_TIME))
    ids = sorted([uuid4(), uuid4(), uuid4()])
    for event_id, offset in [(ids[0], 1), (ids[2], 0), (ids[1], 0)]:
        insert(db, TimelineEvent(id=event_id, shipment_id=parcel.id,
                                 event_type="test", sanitized_summary="test",
                                 occurred_at=LOCAL_TIME + timedelta(minutes=offset)))
    db.expire_all()
    assert [m.sequence_no for m in chat.messages] == [1, 2]
    assert [e.id for e in parcel.timeline] == [ids[1], ids[2], ids[0]]
