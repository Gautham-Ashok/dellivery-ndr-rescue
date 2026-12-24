"""No live credentials, real TMS, or shared database in these tests."""

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, event as listen, select
from sqlalchemy.orm import sessionmaker

from backend.app.core.config import Settings
from backend.app.core.identity import IdentityError, fingerprint, tenant_code
from backend.app.db.base import Base
from backend.app.integrations.tms import TMSClient
from backend.app.integrations.tms.exceptions import (
    AuthenticationError, ConfigurationError, InvalidRequestError, NotFoundError, RateLimitError,
)
from backend.app.integrations.tms.rate_limiter import RateLimiter
from backend.app.models import (
    BrandConfig, Conversation, Message, NDREvent, Operation, Shipment, Tenant, TimelineEvent,
)
from backend.app.services.ingestion import IngestionService
from backend.app.services.operations import OperationService
from backend.app.services.privacy import extract_address, redact
from backend.app.services.protection import ProtectionError
from backend.app.services.workers import Workers
from .test_operations import BookingServer
from .test_tms import event, page, shipment
from .test_writes import BOOK, Clock


class Sandbox:
    def __init__(self):
        self.booking = BookingServer()
        self.row = event(status="open")
        self.row["customer"]["phone"] = "+91 00000-00000"
        self.details = shipment()
        self.seen = []
        self.limiter = RateLimiter()

    def client(self, **kwargs):
        return TMSClient(**kwargs, limiter=self.limiter, transport=httpx.MockTransport(self.handle))

    def handle(self, req):
        auth = req.headers["authorization"]
        self.seen.append((req.method, req.url.path))
        if auth == "Bearer rejected":
            return httpx.Response(401)
        if req.method == "POST":
            return self.booking(req)
        if "page" in req.url.params:
            number = int(req.url.params["page"])
            return httpx.Response(200, json=page(number, 7 if number == 1 else None,
                                                 data=[self.row]))
        if "awb" in req.url.params:
            return httpx.Response(200, json={"data": [self.row] if self.row else []})
        return httpx.Response(200, json=self.details)


def environment(sessions):
    settings = Settings(_env_file=None, tms_api_key="dev-test", identity_hmac_key=uuid4().hex,
                        payload_encryption_key=Fernet.generate_key().decode(),
                        polling_enabled=False, recovery_enabled=False)
    clock = Clock()
    server = Sandbox()
    intake = IngestionService(sessions, settings, clock, server.client)
    return SimpleNamespace(intake=intake, server=server, settings=settings, clock=clock,
                           sessions=sessions, ingest=intake.ingest_by_awb)


@pytest.fixture
def env(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "only.db"), hide_parameters=True)

    @listen.listens_for(engine, "connect")
    def configure(conn, _):
        conn.create_function("octet_length", 1, len)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.isolation_level = None

    @listen.listens_for(engine, "begin")
    def lock(conn):
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    Base.metadata.create_all(engine)
    try:
        yield environment(sessionmaker(engine))
    finally:
        engine.dispose()


def check_duplicate(env):
    first = env.ingest("unit-awb", "eval-test")
    again = env.ingest("unit-awb", "eval-test")
    assert first.case == again.case and first.created and not again.created
    assert first.initial_contact_candidate and not again.initial_contact_candidate
    assert first.language is None and first.policy.actions == {"opt_out"}
    with env.sessions() as db:
        parcel = db.get(Shipment, first.case.shipment_id)
        chat = db.get(Conversation, first.case.conversation_id)
        assert not chat.first_contact_at and not chat.messages and parcel.city is None
        assert len(parcel.customer_fingerprint) == 32
        assert len(db.scalars(select(TimelineEvent).filter_by(conversation_id=chat.id)).all()) == 3
    return first.case


def test_duplicate(env, caplog):
    check_duplicate(env)
    for value in ("unit-name", "unit-awb", "eval-test", "00000-00000"):
        assert value not in caplog.text


def test_concurrent(env):
    with ThreadPoolExecutor(4) as executor:
        results = list(executor.map(lambda _: env.ingest("unit-awb"), range(4)))
    assert len({r.case for r in results}) == 1
    assert sum(r.initial_contact_candidate for r in results) == 1
    with env.sessions() as db:
        for model in (Shipment, Tenant, NDREvent, Conversation):
            assert db.scalars(select(model)).one()
        assert not db.scalar(select(Message))


@pytest.mark.parametrize("awb,key,error", [
    ("", "key", InvalidRequestError), ("../bad", "key", InvalidRequestError),
    ("unit-awb", None, ConfigurationError), ("unit-awb", "", ConfigurationError),
    ("unit-awb", "rejected", AuthenticationError), ("unit-awb", "missing", NotFoundError),
])
def test_rejected(env, awb, key, error):
    if key == "missing":
        env.server.row = None
    with pytest.raises(error):
        env.ingest(awb, key)
    with env.sessions() as db:
        assert not db.scalar(select(Tenant)) and not db.scalar(select(Shipment))


def test_tenant_and_restart(env):
    case = check_duplicate(env)
    other = env.ingest("unit-awb").case
    assert case.tenant_id != other.tenant_id
    restarted = IngestionService(env.sessions, env.settings, env.clock, env.server.client)
    secret = restarted.identity.credential(case.tenant_id, case.conversation_id)
    assert restarted.identity.for_conversation(case.conversation_id) == secret
    assert secret.get_secret_value() == "eval-test"
    assert "eval-test" not in repr(secret)
    with pytest.raises(IdentityError):
        restarted.identity.credential(other.tenant_id, case.conversation_id)
    with env.sessions() as db:
        row = db.get(Tenant, case.tenant_id)
        assert row.tenant_code == tenant_code(env.settings, "eval-test")
        assert b"eval-test" not in row.credential_ciphertext
    env.clock.wait(86401)
    with pytest.raises(IdentityError):
        restarted.identity.credential(case.tenant_id, case.conversation_id)
    restarted.identity.purge_expired()
    with env.sessions() as db:
        assert db.get(Tenant, case.tenant_id).credential_ciphertext is None


def test_policy_new_attempt_and_ownership(env):
    old = env.ingest("unit-awb").case
    with env.sessions.begin() as db:
        chat = db.get(Conversation, old.conversation_id)
        chat.owner, chat.state = "human", "resolved"
        db.add(BrandConfig(tenant_id=old.tenant_id, brand="unit-brand", tone="calm",
                           allowed_actions=["reattempt", "refund"], supported_languages=["hi"],
                           reminder_delay_minutes=40))
    assert not env.ingest("unit-awb").initial_contact_candidate
    env.server.row.update(ndr_id="next", attempt_no=2)
    env.server.row["customer"]["preferred_language"] = "hi"
    new = env.ingest("unit-awb")
    assert new.case.shipment_id == old.shipment_id and new.case.conversation_id != old.conversation_id
    assert new.policy.actions == {"reattempt", "opt_out"} and new.language == "hi"
    assert new.policy.reminder_minutes == 40 and new.policy.tone == "calm"
    with env.sessions() as db:
        chat = db.get(Conversation, old.conversation_id)
        assert chat.owner == "human" and chat.state == "resolved"


def test_fingerprint(env):
    fp = lambda code, phone: fingerprint(env.settings, code, phone)
    assert fp("a", "0" * 10) == fp("a", "+91 00000-00000") != fp("b", "0" * 10)
    assert fp("a", None) is None
    env.server.row["customer"].pop("phone")
    assert env.ingest("unit-awb").suppressed


@pytest.mark.parametrize("remote", [True, False])
def test_suppression_across_shipments(env, remote):
    env.server.details["opted_out"] = remote
    result = env.ingest("unit-awb")
    assert result.suppressed == remote
    if not remote:
        with env.server.client(settings=env.settings) as client:
            service = OperationService(env.sessions, client, env.settings, env.clock)
            service.stop(result.case, fingerprint(env.settings, client.tenant_code, "0" * 10))
    env.server.details.update(awb="another", opted_out=False)
    env.server.row.update(awb="another", ndr_id="different")
    other = env.ingest("another")
    assert other.suppressed and not other.initial_contact_candidate


@pytest.mark.parametrize("value", [
    "+91 00000-00000", "00000 00000", "mail@example.invalid", "Flat 42, Test Road 000001",
    "https://pay.invalid/test", "API key: synthetic-private", "पता: मकान ४, गली",
    "வீடு 4, மாதிரி தெரு", "mera pata yahan", "Example Person", "uncertain private text",
])
def test_private(value):
    result = redact(value, ["Example Person"])
    assert value not in repr(result) and result.llm_input is None


def test_local_extraction():
    parts = extract_address("Flat 42, landmark: fictional, city: Example, 000001")
    assert parts.city.get_secret_value() == "Example" and parts.pincode
    assert parts.landmark and parts.line1 and "fictional" not in repr(parts)
    assert redact("ஆம்").llm_input == "YES"


def test_credentials_required(env):
    env.settings.identity_hmac_key = None
    with pytest.raises(IdentityError):
        env.ingest("unit-awb")
    env.settings.payload_encryption_key = None
    with pytest.raises(ProtectionError):
        IngestionService(env.sessions, env.settings)
    assert not env.server.seen


def test_poll(env):
    jobs = Workers(env.intake)
    try:
        assert jobs.poll() == 1 and jobs.poll() == 0
        assert len(env.server.seen) == 3
        assert jobs.poll() == 0
        jobs.poll_lock.acquire()
        assert jobs.poll() == 0
    finally:
        jobs.close()


def test_background_capacity():
    limiter = RateLimiter(lambda: 0)
    for _ in range(20):
        limiter.acquire(b"test", 1, background=True)
    with pytest.raises(RateLimitError):
        limiter.acquire(b"test", 1, background=True)
    limiter.acquire(b"test", 1)


def test_shutdown(env):
    jobs = Workers(env.intake)
    jobs.start()
    assert not jobs.threads
    env.settings.polling_enabled = env.settings.recovery_enabled = True
    env.settings.reminders_enabled = True
    jobs.start()
    jobs.close()
    assert len(jobs.threads) == 3 and not any(t.is_alive() for t in jobs.threads)
    with jobs.capacity, jobs.capacity:
        assert not jobs.capacity.acquire(blocking=False)
    assert not env.server.seen


def test_cold_start_and_idle_intervals(env, monkeypatch):
    from unittest.mock import Mock

    jobs = Workers(env.intake)
    env.settings.reminders_enabled = env.settings.recovery_enabled = True
    env.settings.reminder_interval_seconds = env.settings.recovery_interval_seconds = 360
    thread = Mock()
    monkeypatch.setattr("backend.app.services.workers.Thread", thread)
    jobs.start()
    assert thread.call_count == 2
    for call in thread.call_args_list:
        _, interval, first_delay = call.kwargs["args"]
        assert (interval, first_delay) == (360, 60)
    jobs.stop.wait = Mock(side_effect=[False, False, True])
    cycle = Mock()
    jobs._loop(cycle, interval, first_delay)
    assert cycle.call_count == 2
    assert [c.args[0] for c in jobs.stop.wait.call_args_list] == [60, 360, 360]
    jobs.close()


def pending(env):
    case = env.ingest("unit-awb", "eval-test").case
    with env.server.client(settings=env.settings, api_key="eval-test") as client:
        service = OperationService(env.sessions, client, env.settings, env.clock)
        proposal = service.propose(case, BOOK)
        identifier = service.confirm(case, proposal, BOOK, confirmed=True)
    with env.sessions() as db:
        key = db.get(Operation, identifier).idempotency_key
    return identifier, key


@pytest.mark.parametrize("stale", [False, True])
def test_recovery(env, stale):
    identifier, key = pending(env)
    if stale:
        with env.sessions.begin() as db:
            op = db.get(Operation, identifier)
            op.status, op.next_retry_at = "processing", env.clock()
    jobs = Workers(env.intake)
    assert jobs.recover() == 1 and jobs.recover() == 0
    assert len(env.server.booking.bookings) == 1
    assert [k for k, _ in env.server.booking.requests] == [str(key), str(key)]
    with env.sessions() as db:
        assert db.get(Operation, identifier).status == "succeeded"


def test_expiry_review(env):
    identifier, _ = pending(env)
    env.clock.wait(86401)
    jobs = Workers(env.intake)
    assert jobs.recover() == jobs.recover() == 0
    assert not env.server.booking.requests
    with env.sessions() as db:
        assert db.get(Operation, identifier).review_required


def test_uncertainty_never_reposts(env):
    identifier, _ = pending(env)
    env.server.booking.mode = "inconclusive"
    jobs = Workers(env.intake)
    assert jobs.recover() == 1 and jobs.recover() == 0
    with env.sessions() as db:
        op = db.get(Operation, identifier)
        assert op.review_required and op.status == "pending_reconciliation"


def test_recovery_deferral_and_limit(env):
    identifier, _ = pending(env)
    env.server.details["awb"] = "other"
    jobs = Workers(env.intake)
    for attempt in range(5):
        assert jobs.recover() == 1 and jobs.recover() == 0
        env.clock.wait(60 * 2**attempt)
    assert jobs.recover() == 0
    assert not env.server.booking.requests
    with env.sessions() as db:
        assert db.get(Operation, identifier).review_required


def test_existing_uncertainty_only_reads(env):
    identifier, _ = pending(env)
    with env.sessions.begin() as db:
        db.get(Operation, identifier).status = "pending_reconciliation"
    jobs = Workers(env.intake)
    assert jobs.recover() == 1 and jobs.recover() == 0
    assert not env.server.booking.requests


def test_permanent_rejection_is_terminal(env):
    identifier, _ = pending(env)
    env.server.booking.mode = "reject"
    jobs = Workers(env.intake)
    assert jobs.recover() == 1 and jobs.recover() == 0
    with env.sessions() as db:
        assert db.get(Operation, identifier).status == "failed"


def test_stale_remote_stop_blocks_booking(env):
    identifier, _ = pending(env)
    env.server.details["opted_out"] = True
    with env.sessions.begin() as db:
        db.get(Operation, identifier).status = "processing"
    assert Workers(env.intake).recover() == 1
    assert not env.server.booking.requests


def test_conflicting_event_id_rolls_back(env):
    from backend.app.integrations.tms.exceptions import InvalidResponseError

    env.ingest("unit-awb")
    env.server.row["awb"] = env.server.details["awb"] = "another"
    with pytest.raises(InvalidResponseError):
        env.ingest("another")
    with env.sessions() as db:
        assert db.scalars(select(Shipment)).one().awb == "unit-awb"


def test_app_lifespan_stops_workers(env):
    from fastapi.testclient import TestClient
    from backend.app.main import create_app

    env.settings.polling_enabled = env.settings.recovery_enabled = True
    env.settings.database_url = None
    from unittest.mock import patch
    with patch("backend.app.db.session.build_engine", return_value=env.sessions.kw["bind"]):
        with TestClient(create_app(env.settings)) as client:
            assert client.get("/health").status_code == 200
    assert not env.server.seen
