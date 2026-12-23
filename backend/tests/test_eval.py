"""Real HTTP handlers and durable service. Only the transport, clock and DB are local."""
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from backend.app.agents.orchestrator import Orchestrator
from backend.app.api.eval import get_orchestrator, public_id
from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.models import Conversation, Message, Operation
from backend.app.schemas.eval import MessageRequest, StartRequest
from backend.app.services.ingestion import IngestionService
from scripts.demo_conversations import demo

START = "/api/eval/conversations"
TURN = START + "/{id}/messages"
BODY = {"awb": "fiction", "tms_api_key": "evaluator-only"}


@contextmanager
def server(run):
    settings = run.settings.model_copy(update=dict(eval_enabled=True, polling_enabled=False,
        recovery_enabled=False, reminders_enabled=False, database_url=None))
    api = create_app(settings)
    api.dependency_overrides[get_orchestrator] = lambda: Orchestrator(
        IngestionService(run.sessions, settings, lambda: run.now, run.client))
    with TestClient(api) as client:
        yield client


@pytest.fixture
def env():
    with demo() as run, server(run) as client:
        yield run, client


def check(response, start=False):
    assert response.status_code == 200
    body = response.json()
    assert set(body) == ({"conversation_id", "messages"} if start else {"messages"})
    if start:
        assert isinstance(body["conversation_id"], str) and body["conversation_id"]
    assert isinstance(body["messages"], list)
    for reply in body["messages"]:
        assert set(reply) == {"text"} and isinstance(reply["text"], str) and reply["text"]
    return body


def begin(client, body=BODY):
    started = check(client.post(START, json=body), True)
    assert len(started["messages"]) == 1
    return TURN.format(id=started["conversation_id"])


def send(client, url, text):
    return [m["text"] for m in check(client.post(url, json={"text": text}))["messages"]]


def test_disabled():
    settings = Settings(_env_file=None, eval_enabled=False, database_url=None,
                        polling_enabled=False, recovery_enabled=False, reminders_enabled=False)
    with TestClient(create_app(settings)) as client:
        for route in (START, TURN):
            assert client.post(route.format(id="dummy"), json={}).status_code == 404
            assert route not in client.get("/openapi.json").json()["paths"]
        assert client.get("/health").status_code == 200
        assert client.get("/health/ready").status_code == 503


def test_enabled_and_documented(env):
    _, client = env
    paths = client.get("/openapi.json").json()["paths"]
    assert {p for p in paths if p.startswith("/api/eval")} == {START, TURN}
    for path in [START, TURN]:
        assert set(paths[path]) == {"post"} and "security" not in paths[path]["post"]
        assert client.get(path.format(id="demo")).status_code == 405
    assert client.get("/health").status_code == 200
    assert client.get("/health/ready").status_code == 503


@pytest.mark.parametrize("body", [
    {}, {"awb": "private"}, {"tms_api_key": "private"}, dict(BODY, awb="../private"),
    dict(BODY, tms_api_key=""), dict(BODY, tms_api_key=" private"),
    dict(BODY, tms_api_key=None), dict(BODY, tms_api_key=123),
    dict(BODY, awb=""), dict(BODY, awb="a"*101), dict(BODY, url="private"),
])
def test_invalid_start(env, body):
    run, client = env
    run.respond = lambda _: pytest.fail("Invalid input reached transport")
    res = client.post(START, json=body)
    assert res.status_code == 422 and res.json() == {"detail": "invalid_request"}


@pytest.mark.parametrize("body", [{}, {"text": ""}, {"text": "   "}, {"text": 1},
                                  {"text": "private"*1000}, {"text": "private", "key": "private"}])
def test_invalid_message(env, body):
    _, client = env
    res = client.post(begin(client), json=body)
    assert res.status_code == 422 and "private" not in res.text


def test_private_errors_and_logs(env, caplog):
    run, client = env
    caplog.set_level(logging.DEBUG)
    url = begin(client)
    send(client, url, "private-submitted-text")
    res = client.post(START, content=b'{"tms_api_key":"private-secret",', headers={"content-type":"application/json"})
    assert res.status_code == 422
    output = res.text + caplog.text + repr(StartRequest(**BODY)) + repr(MessageRequest(text="private-submitted-text"))
    for value in ("private-secret", "private-submitted-text", BODY["tms_api_key"], run.key,
                  "fiction", url.split("/")[-2]):
        assert value not in output


@pytest.mark.parametrize("status,expected", [(401, 401), (403, 401), (404, 404), (429, 429), (500, 503)])
def test_upstream_errors(env, status, expected):
    run, client = env
    keys = []

    def fail(req):
        keys.append(req.headers["authorization"] == "Bearer evaluator-only")
        return httpx.Response(status, text="private-upstream")

    run.respond = fail
    res = client.post(START, json=BODY)
    assert res.status_code == expected and "private" not in res.text
    assert keys and all(keys)
    with run.sessions() as db:
        assert not db.scalar(select(Conversation))


def test_database_unavailable(env):
    _, client = env

    def broken():
        raise OperationalError("private-db", {}, RuntimeError("private-secret"))

    client.app.dependency_overrides[get_orchestrator] = broken
    res = client.post(START, json=BODY)
    assert res.status_code == 503 and res.json() == {"detail": "service_unavailable"}


def test_identifiers(env):
    run, client = env
    for identifier, code in [("bad", 422), (str(uuid4()), 404), (public_id(run.bot, str(uuid4())), 404)]:
        res = client.post(TURN.format(id=identifier), json={"text":"yes"})
        assert res.status_code == code
    url = begin(client)
    other = begin(client, dict(BODY, tms_api_key="separate"))
    assert url != other
    forged = url.split(".")[0] + "." + other.split(".")[1]
    assert client.post(forged, json={"text":"STOP"}).status_code == 404
    assert not run.writes


def test_restart_and_repeated_start(env):
    run, client = env
    original = run.respond
    checks = []

    def auth(req):
        checks.append(req.headers["authorization"] == "Bearer evaluator-only")
        return original(req)

    run.respond = auth
    url = begin(client)
    second = check(client.post(START, json=BODY), True)
    assert not second["messages"] and url == TURN.format(id=second["conversation_id"])
    with run.sessions() as db:
        assert db.scalars(select(Message)).one().sender == "assistant"
        assert db.scalars(select(Conversation)).one().first_contact_at
    assert "confirm" in send(client, url, "tomorrow evening")[0]
    assert not run.writes
    with server(run) as restarted:
        assert "scheduled" in send(restarted, url, "yes")[0]
        assert send(restarted, url, "yes") == []
        assert not check(restarted.post(START, json=BODY), True)["messages"]
    assert len(run.writes) == 1 and all(checks)


@pytest.mark.parametrize("reason,lang,turns,action", [
    ("FUTURE_DELIVERY_REQUESTED", "hinglish", ["Kal subah", "Haan lekin shaam", "haan"], "reattempt"),
    ("COD_NOT_READY", "hi", ["ऑनलाइन भुगतान", "हाँ"], "payment-mode"),
    ("CUSTOMER_NOT_REACHABLE", "ta", ["நாளை காலை", "சரி"], "reattempt"),
    ("CUSTOMER_REFUSED", "en", ["never ordered", "return it", "yes"], "rto"),
    ("ADDRESS_ISSUE", "en", ["Flat 8 Demo Road, near Park, 000000", "000001", "yes"], "address"),
])
def test_actions(env, reason, lang, turns, action):
    run, client = env
    run.reason, run.language = reason, lang
    url = begin(client)
    for text in turns[:-1]:
        replies = send(client, url, text)
        assert len(replies) == 1 and not run.writes
        if "000000" in text:
            assert "don't serve" in replies[0]
    assert len(send(client, url, turns[-1])) == 1
    assert [op for op, _ in run.writes.values()] == [action]
    if lang == "hinglish":
        assert run.details["next_attempt"]["slot"] == "evening"


@pytest.mark.parametrize("text,fragment", [("stop wasting my time", "close"), ("weather?", "delivery"),
                                            ("refund please", "can't guarantee"), ("discount", "can't guarantee")])
def test_safety(env, text, fragment):
    run, client = env
    url = begin(client)
    assert fragment in send(client, url, text)[0]
    if "close" == fragment:
        assert not send(client, url, "yes")
    assert not run.writes


def test_takeover_and_stop(env):
    run, client = env
    url = begin(client)
    send(client, url, "tomorrow evening")
    with run.sessions() as db:
        identifier = db.scalars(select(Conversation.id)).one()
    run.bot.take_over(identifier)
    assert not send(client, url, "yes") and not run.writes
    for text in ["STOP", "yes", "STOP"]:
        assert send(client, url, text) == []
    assert [a for a, _ in run.writes.values()] == ["opt-out"]


def test_pending_stop(env):
    run, client = env
    url = begin(client)
    send(client, url, "today morning")
    assert not send(client, url, "stop")
    assert not send(client, url, "yes")
    assert [a for a, _ in run.writes.values()] == ["opt-out"]


def test_concurrent(env):
    run, client = env
    url = begin(client)
    send(client, url, "Friday morning")
    with ThreadPoolExecutor(3) as pool:
        replies = list(pool.map(lambda _: send(client, url, "yes"), range(3)))
    assert sum(bool(r) for r in replies) == 1 and len(run.writes) == 1
    with run.sessions() as db:
        assert db.scalars(select(Operation)).one().status == "succeeded"


def test_drop_after_booking(env):
    run, client = env
    original = run.respond
    attempts = []

    def lose(req):
        response = original(req)
        if req.method == "POST":
            attempts.append((req.headers["Idempotency-Key"], req.content))
            if len(attempts) == 1:
                raise httpx.ReadTimeout("private")
        return response

    run.respond = lose
    url = begin(client)
    send(client, url, "tomorrow evening")
    assert not attempts
    assert "scheduled" in send(client, url, "yes")[0]
    assert len(attempts) == 2 and attempts[0] == attempts[1] and len(run.writes) == 1


def test_uncertain(env):
    run, client = env
    url = begin(client)
    send(client, url, "tomorrow evening")
    run.outage = True
    assert "couldn't verify" in send(client, url, "yes")[0]
    assert not send(client, url, "yes")
    with run.sessions() as db:
        assert db.scalars(select(Operation)).one().status == "pending_reconciliation"


def test_expired(env):
    run, client = env
    url = begin(client)
    send(client, url, "return it")
    run.advance(90000)
    assert "couldn't verify" in send(client, url, "yes")[0]
    assert not run.writes


def test_ambiguous_sunday_and_switch(env):
    run, client = env
    url = begin(client)
    for text in ("tomorrow or Saturday morning", "Sunday evening", "January 2 or January 3 morning"):
        assert "2026-01-02" in send(client, url, text)[0]
        send(client, url, "yes")
        assert not run.writes
    assert "सुबह" in send(client, url, "कल सुबह")[0]
    assert "morning" in send(client, url, "English please")[0]
    assert "scheduled" in send(client, url, "yes")[0]


@pytest.mark.parametrize("status", ["DELIVERED", "RTO_CONFIRMED", "REATTEMPT_SCHEDULED"])
def test_remote_change_while_waiting(env, status):
    run, client = env
    url = begin(client)
    send(client, url, "tomorrow morning")
    run.details["status"] = status
    assert "couldn't verify" in send(client, url, "yes")[0]
    assert not run.writes


def test_stop_during_preflight(env):
    run, client = env
    url = begin(client)
    send(client, url, "tomorrow morning")
    started, release = Event(), Event()
    original = run.respond

    def hold_preflight(request):
        response = original(request)
        if request.method == "GET" and not started.is_set():
            started.set()
            assert release.wait(10)
        return response

    run.respond = hold_preflight
    with ThreadPoolExecutor(1) as pool:
        in_flight = pool.submit(send, client, url, "yes")
        try:
            assert started.wait(10)
            assert not send(client, url, "STOP")
        finally:
            release.set()
        assert not in_flight.result()
    assert [action for action, _ in run.writes.values()] == ["opt-out"]


def test_suppression_before_start(env):
    run, client = env
    run.details["opted_out"] = True
    res = client.post(START, json=BODY)
    assert res.status_code == 409 and res.json() == {"detail": "conversation_unavailable"}
    with run.sessions() as db:
        assert not db.scalar(select(Message))


def test_unhandled_exception_is_private(env, caplog):
    run, client = env

    def fail(_):
        raise RuntimeError("private-exception")

    run.respond = fail
    res = client.post(START, json=BODY)
    assert res.status_code == 500
    assert "private-exception" not in caplog.text + res.text
