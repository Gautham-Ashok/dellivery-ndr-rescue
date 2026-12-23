"""Real commits only in an isolated temporary SQLite file. No configured database."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from backend.app.core.config import Settings
from backend.app.db.base import Base
from backend.app.integrations.tms.writes import AddressUpdate, Prepaid, RTO, Reattempt
from backend.app.models import (
    Conversation, NDREvent, Operation, OptOut, Shipment, Tenant, TimelineEvent,
)
from backend.app.services.operations import Case, OperationError, OperationService
from backend.app.services.protection import ProtectionError
from .test_writes import ADDRESS, BOOK, NOW, Clock, booked, mock_client, snapshot


class BookingServer:
    def __init__(self):
        self.requests = []
        self.bookings = {}
        self.mode = "drop_first"
        self.initial = snapshot()

    def __call__(self, req):
        if req.method == "GET":
            if req.url.path.startswith("/v1/pincodes/"):
                return httpx.Response(200, json=dict(pincode="000001", valid=True, serviceable=True))
            data = booked() if self.bookings and self.mode != "inconclusive" else self.initial
            return httpx.Response(200, json=data)
        key = req.headers["Idempotency-Key"]
        self.requests.append((key, req.content))
        if self.mode == "reject":
            return httpx.Response(422, text="synthetic-private")
        if self.mode == "outage":
            return httpx.Response(500)
        if self.mode == "stop":
            return httpx.Response(200, json=snapshot(opted_out=True))
        # The booking exists BEFORE any response can be lost.
        self.bookings.setdefault(key, booked())
        if self.mode == "crash":
            raise SystemExit("simulated process exit")
        if self.mode in ("lost", "inconclusive") or (self.mode == "drop_first" and len(self.requests) == 1):
            raise httpx.ReadTimeout("synthetic-private")
        return httpx.Response(200, json=self.bookings[key])


@pytest.fixture
def env(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "isolated.db"), hide_parameters=True)

    @event.listens_for(engine, "connect")
    def configure(conn, _):
        conn.create_function("octet_length", 1, len)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.isolation_level = None

    @event.listens_for(engine, "begin")
    def lock(conn):
        # SQLite lacks SELECT FOR UPDATE. Serialize test transactions at BEGIN.
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    Base.metadata.create_all(engine, tables=[
        table for table in Base.metadata.sorted_tables if table.name != "brand_configs"
    ])
    sessions = sessionmaker(engine)
    fake = BookingServer()
    clock = Clock()
    settings = Settings(_env_file=None, payload_encryption_key=Fernet.generate_key().decode())
    with mock_client(fake, clock) as client:
        service = OperationService(sessions, client, settings, clock)
        with sessions.begin() as db:
            tenant = Tenant(tenant_code=client.tenant_code)
            db.add(tenant)
            db.flush()
            parcel = Shipment(tenant_id=tenant.id, payment_mode="COD", awb="unit-awb",
                              cod_amount=10, brand="unit")
            db.add(parcel)
            db.flush()
            ndr = NDREvent(tenant_id=tenant.id, shipment_id=parcel.id, external_ndr_id="unit",
                           reason_code="TEST", attempt_no=1, attempted_at=NOW)
            db.add(ndr)
            db.flush()
            chat = Conversation(shipment_id=parcel.id, ndr_id=ndr.id)
            db.add(chat)
            db.flush()
            case = Case(tenant.id, parcel.id, chat.id)
        yield SimpleNamespace(service=service, sessions=sessions, server=fake,
                              case=case, clock=clock, settings=settings)
    engine.dispose()


def confirm(env, request=BOOK):
    proposal = env.service.propose(env.case, request)
    return env.service.confirm(env.case, proposal, request, confirmed=True)


def test_lost_response_exactly_one_booking(env):
    op_id = confirm(env)
    assert env.service.execute(env.case, op_id) == "succeeded"
    assert env.service.execute(env.case, op_id) == "succeeded"
    assert len(env.server.requests) == 2 and len(env.server.bookings) == 1
    with env.sessions() as db:
        op = db.scalars(select(Operation)).one()
        assert op.status == "succeeded"
        assert env.server.requests == [(str(op.idempotency_key), BOOK.model_dump_json().encode())] * 2
        stages = set(db.scalars(select(TimelineEvent.event_type)))
        assert {"operation_created", "confirmation_received", "write_attempted",
                "retry_scheduled", "write_succeeded"} <= stages


def test_concurrent_confirmations_and_execution(env):
    proposal = env.service.propose(env.case, BOOK)
    barrier = Barrier(2)

    def run(_):
        barrier.wait(timeout=5)
        op_id = env.service.confirm(env.case, proposal, BOOK, confirmed=True)
        env.service.execute(env.case, op_id)
        return op_id

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(run, range(2)))
    assert ids[0] == ids[1]
    assert len(env.server.bookings) == 1 and len(env.server.requests) == 2
    with env.sessions() as db:
        assert db.scalars(select(Operation)).one().status == "succeeded"


def test_restart_after_remote_commit(env):
    env.server.mode = "crash"
    op_id = confirm(env)
    with pytest.raises(SystemExit):
        env.service.execute(env.case, op_id)
    assert len(env.server.bookings) == 1
    env.server.mode = "recover"
    with mock_client(env.server, env.clock) as client:
        restarted = OperationService(env.sessions, client, env.settings, env.clock)
        assert restarted.execute(env.case, op_id) == "processing"
        assert len(env.server.requests) == 1
        env.clock.wait(361)
        assert restarted.execute(env.case, op_id) == "succeeded"
    assert len(env.server.requests) == 2 and len(env.server.bookings) == 1
    assert env.server.requests[0] == env.server.requests[1]


@pytest.mark.parametrize("mode,outcome", [
    ("lost", "succeeded"), ("inconclusive", "pending_reconciliation"),
])
def test_multiple_lost_responses(env, mode, outcome):
    env.server.mode = mode
    op_id = confirm(env)
    assert env.service.execute(env.case, op_id) == outcome
    assert len(env.server.requests) == 5 and len(env.server.bookings) == 1
    assert env.service.execute(env.case, op_id) == outcome
    assert len(env.server.requests) == 5
    with env.sessions() as db:
        stages = set(db.scalars(select(TimelineEvent.event_type)))
        assert {"outcome_uncertain", "reconciliation_attempted"} <= stages
        assert ("reconciliation_succeeded" if mode == "lost" else "human_review_required") in stages


def test_historical_booking_is_not_proof(env):
    env.server.initial = booked()
    env.server.mode = "outage"
    assert env.service.execute(env.case, confirm(env)) == "pending_reconciliation"


@pytest.mark.parametrize("stale", [False, True])
def test_wrong_remote_shipment_blocks_dispatch(env, stale):
    op_id = confirm(env)
    if stale:
        env.server.mode = "crash"
        with pytest.raises(SystemExit):
            env.service.execute(env.case, op_id)
        env.clock.wait(361)
        env.server.mode = "inconclusive"
    env.server.initial["awb"] = "other-awb"
    expected = "pending_reconciliation" if stale else "pending"
    assert env.service.execute(env.case, op_id) == expected
    assert len(env.server.requests) == int(stale)


def test_rejected_request_and_later_confirmation(env):
    env.server.mode = "reject"
    first = confirm(env)
    assert env.service.execute(env.case, first) == "failed"
    second = confirm(env)
    assert second != first
    env.server.mode = "success"
    assert env.service.execute(env.case, second) == "succeeded"


def test_wrong_confirmation_and_payload(env):
    proposal = env.service.propose(env.case, BOOK)
    changed = Reattempt(date=BOOK.date, slot="evening", note="different")
    for identity, request, confirmed in [(uuid4(), BOOK, True), (proposal, changed, True),
                                          (proposal, BOOK, False)]:
        with pytest.raises(OperationError):
            env.service.confirm(env.case, identity, request, confirmed=confirmed)
    actual = env.service.confirm(env.case, proposal, BOOK, confirmed=True)
    assert env.service.confirm(env.case, proposal, BOOK, confirmed=True) == actual
    with pytest.raises(OperationError):
        env.service.confirm(env.case, proposal, changed, confirmed=True)


def test_ownership(env):
    op_id = confirm(env)
    case = env.case
    for invalid in [Case(uuid4(), case.shipment_id, case.conversation_id),
                    Case(case.tenant_id, uuid4(), case.conversation_id)]:
        with pytest.raises(OperationError):
            env.service.execute(invalid, op_id)
    with mock_client(env.server, env.clock, key="different-key") as other:
        with pytest.raises(OperationError):
            OperationService(env.sessions, other, env.settings, env.clock).execute(case, op_id)
    assert not env.server.requests


def test_rto_requires_explicit_confirmation(env):
    request = RTO(reason="Customer confirmed refusal")
    proposal = env.service.propose(env.case, request)
    with pytest.raises(OperationError):
        env.service.confirm(env.case, proposal, request, confirmed=False)
    assert not env.server.requests


def test_no_second_prepaid_transition(env):
    with env.sessions.begin() as db:
        db.get(Shipment, env.case.shipment_id).payment_mode = "PREPAID"
    with pytest.raises(OperationError):
        env.service.propose(env.case, Prepaid())


@pytest.mark.parametrize("mode,expected", [("outage", "pending_reconciliation"), ("stop", "succeeded")])
def test_stop_is_immediate_even_without_encryption(env, mode, expected):
    env.settings.payload_encryption_key = None
    env.server.mode = mode
    identity = b"x" * 32
    op_id = env.service.stop(env.case, identity)
    assert env.service.suppressed(env.case.tenant_id, identity)
    assert not env.server.requests
    assert env.service.execute(env.case, op_id) == expected
    assert env.service.suppressed(env.case.tenant_id, identity)
    assert env.service.stop(env.case, identity) == op_id
    with env.sessions() as db:
        assert db.scalars(select(OptOut)).one().sync_status == ("synced" if mode == "stop" else "failed")


def test_private_address_and_timeline(env, caplog):
    address = AddressUpdate(**ADDRESS)
    proposal = env.service.propose(env.case, address)
    with env.sessions() as db:
        assert b"Test Block" not in db.get(Conversation, env.case.conversation_id).pending_payload_ciphertext
    op_id = env.service.confirm(env.case, proposal, address, confirmed=True)
    env.server.mode = "reject"
    assert env.service.execute(env.case, op_id) == "failed"
    with env.sessions() as db:
        assert b"Test Block" not in db.get(Operation, op_id).confirmed_payload_ciphertext
        output = caplog.text + " ".join(db.scalars(select(TimelineEvent.sanitized_summary)))
        assert not any(value in output for value in [*ADDRESS.values(), "unit-key", "synthetic-private"])


def test_expired_date_never_replaced(env):
    op_id = confirm(env)
    env.clock.wait(4 * 86400)
    assert env.service.execute(env.case, op_id) == "failed"
    assert not env.server.requests


def test_key_mismatch_blocks_dispatch(env):
    op_id = confirm(env)
    env.settings.payload_encryption_key = SecretStr(Fernet.generate_key().decode())
    with pytest.raises(ProtectionError):
        env.service.execute(env.case, op_id)
    assert not env.server.requests


def test_missing_key_does_not_save_pending_data(env):
    env.settings.payload_encryption_key = None
    with pytest.raises(ProtectionError):
        env.service.propose(env.case, AddressUpdate(**ADDRESS))
    with env.sessions() as db:
        assert db.get(Conversation, env.case.conversation_id).pending_payload_ciphertext is None
    assert not env.server.requests


def test_stop_blocks_queued_confirmation(env):
    op = confirm(env)
    env.service.stop(env.case, b"x" * 32)
    assert env.service.execute(env.case, op) == "failed"
    assert not env.server.requests


def test_new_action_after_success_and_no_transaction_during_http(env):
    first = confirm(env)
    assert env.service.execute(env.case, first) == "succeeded"
    next_op = confirm(env, RTO(reason="Customer confirmed refusal"))
    assert first != next_op

    def check(request):
        # A second SQLite writer could not enter BEGIN IMMEDIATE if a lock were held.
        with env.sessions.begin() as db:
            assert db.get(Operation, next_op).status == "processing"
        if request.method == "GET":
            return httpx.Response(200, json=booked())
        return httpx.Response(200, json=snapshot(status="RTO_CONFIRMED"))

    with mock_client(check, env.clock) as client:
        worker = OperationService(env.sessions, client, env.settings, env.clock)
        assert worker.execute(env.case, next_op) == "succeeded"
