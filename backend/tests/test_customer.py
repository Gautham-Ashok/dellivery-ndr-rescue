"""All data and external services in these tests are synthetic."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.agents.turns import Reminders, save
from backend.app.models import Conversation, Message
from backend.tests.customer_fixture import customer_app

HEADERS = {"X-RescueDesk": "1"}


@pytest.fixture
def site():
    with customer_app() as (app, run), TestClient(app, headers=HEADERS) as client:
        assert client.get("/api/customer/session").json()["state"] == "empty"
        yield client, run


def start(client, **options):
    body = dict(reason="CUSTOMER_NOT_REACHABLE", language="en", request_id=str(uuid4()))
    body.update(options)
    return client.post("/api/customer/demo", json=body)


def send(client, chat, **options):
    body = dict(demo=chat["demo"], version=chat["version"], client_id=str(uuid4()))
    body.update(options)
    return client.post("/api/customer/messages", json=body)


def test_customer_booking_and_replay(site):
    client, run = site
    request_id = str(uuid4())
    result = start(client, request_id=request_id)
    assert result.status_code == 200
    chat = result.json()
    assert "HttpOnly" in result.headers["set-cookie"] and "SameSite=strict" in result.headers["set-cookie"]
    assert client.get("/api/customer/messages").json() == chat
    assert start(client, request_id=request_id).json() == chat and run.created == 1
    assert run.key not in result.text and run.details["awb"] not in result.text
    assert "ciphertext" not in result.text and "conversation_id" not in result.text
    chat = send(client, chat, choice="schedule").json()
    assert chat["choices"][:3] == ["2026-01-01", "2026-01-02", "2026-01-03"]
    chat = send(client, chat, choice="2026-01-02").json()
    chat = send(client, chat, choice="morning").json()
    assert chat["proposal"] == "reattempt" and not run.writes
    updated = send(client, chat, text="Actually evening").json()
    assert updated["shipment"]["slot"] == "evening"
    assert send(client, chat, choice="confirm").status_code == 409
    body = dict(demo=updated["demo"], version=updated["version"], language="ta")
    updated = client.post("/api/customer/language", json=body).json()
    assert updated["proposal"] == "reattempt" and updated["language"] == "ta"
    key = str(uuid4())
    done = send(client, updated, choice="confirm", client_id=key).json()
    assert done["ended"] and done["status"] == "reattempt"
    assert done["shipment"]["date"] == "2026-01-02"
    assert send(client, updated, choice="confirm", client_id=key).json() == done
    assert len(run.writes) == 1 and len(done["messages"]) == 11


def test_isolated_session(site):
    client, run = site
    chat = start(client).json()
    with TestClient(client.app, headers=HEADERS) as other:
        assert other.get("/api/customer/messages").status_code == 401
        other.get("/api/customer/session")
        assert send(other, chat, text="Yes").status_code == 401
        own = start(other).json()
        assert own["demo"] != chat["demo"]
        assert send(other, chat, text="yes").status_code == 409
    assert send(client, chat, text="yes", awb="secret-field").status_code == 422
    assert "secret-field" not in start(client, awb="secret-field").text
    assert client.post("/api/customer/demo", headers={"Origin": "https://evil.invalid"}, json={}).status_code == 403
    assert client.post("/api/customer/demo", headers={"X-RescueDesk": ""}, json={}).status_code == 403
    run.advance(7201)
    assert client.get("/api/customer/messages").status_code == 401


def test_uncertain_creation(site):
    client, run = site
    run.uncertain = True
    key = str(uuid4())
    for _ in range(2):
        assert start(client, request_id=key).status_code == 409
    assert client.get("/api/customer/session").json()["state"] == "uncertain"
    assert start(client, previous=key).status_code == 409
    assert run.created == 1


def test_operator_reminder_and_stop(site):
    client, run = site
    chat = start(client).json()
    run.advance(1801)
    Reminders(run.intake).process()
    with run.sessions() as db:
        identifier = db.scalar(select(Conversation.id))
    run.bot.take_over(identifier)
    with run.sessions.begin() as db:
        save(db, db.get(Conversation, identifier), "human", "How can I help?", run.now)
    chat = client.get("/api/customer/messages").json()
    assert len(chat["messages"]) == 3 and chat["human"] and not chat["choices"]
    assert chat["messages"][-1]["sender"] == "human"
    key = str(uuid4())
    reply = send(client, chat, text="Flat 8 Private Road", client_id=key)
    assert "Private Road" not in reply.text and len(reply.json()["messages"]) == 4
    assert send(client, chat, text="Flat 8 Private Road", client_id=key).json() == reply.json()
    stopped = send(client, chat, text="STOP").json()
    assert stopped["status"] == "opt_out" and not stopped["choices"] and stopped["ended"]
    assert stopped["messages"][-1]["sender"] == "customer"
    assert send(client, stopped, text="hi").json() == stopped


def test_start_limit(site):
    client, run = site
    previous = None
    for _ in range(5):
        previous = start(client, previous=previous).json()["demo"]
    assert start(client, previous=previous).status_code == 429
    assert run.created == 5


@pytest.mark.parametrize("reason,choice,proposal", [
    ("COD_NOT_READY", "pay", "prepaid"), ("CUSTOMER_REFUSED", "return", "rto"),
])
def test_other_proposals(site, reason, choice, proposal):
    client, run = site
    chat = start(client, reason=reason, language="hi").json()
    pending = send(client, chat, choice=choice).json()
    assert pending["language"] == "hi" and pending["proposal"] == proposal
    changed = send(client, pending, choice="change").json()
    assert changed["proposal"] is None and not run.writes
    with run.sessions() as db:
        assert len(db.scalars(select(Message)).all()) == 5


def test_address_kept_private(site):
    client, run = site
    chat = start(client, reason="ADDRESS_ISSUE").json()
    assert chat["choices"][0] == "address"
    chat = send(client, chat, choice="address").json()
    for part in ("Flat 21, Synthetic Avenue", "Near Sample School", "000001"):
        result = send(client, chat, text=part)
        assert part not in result.text
        chat = result.json()
    assert chat["proposal"] == "address_update" and not run.writes
    assert chat["shipment"]["address_hint"].endswith("••••01")
    assert "PIN **?" not in chat["messages"][-1]["text"]
    assert send(client, chat, choice="confirm").json()["status"] == "address_update"


def test_payment_requires_verified_mode_and_exact_host(site):
    client, run = site
    chat = start(client, reason="COD_NOT_READY").json()
    pending = send(client, chat, choice="pay").json()
    assert not pending["payment_available"]
    chat = send(client, pending, choice="confirm").json()
    assert chat["payment_available"]
    body = dict(demo=chat["demo"], version=chat["version"])
    for url in ("http://example.invalid/mock", "https://example.invalid.fake/mock"):
        run.details["payment_link"] = url
        assert client.post("/api/customer/payment", json=body).status_code == 503
    run.details["payment_link"] = "https://example.invalid/mock"
    assert client.post("/api/customer/payment", json=body).json() == {"url": run.details["payment_link"]}
    assert "example.invalid" not in client.get("/api/customer/messages").text
    run.details["payment_mode"] = "COD"
    assert client.post("/api/customer/payment", json=body).status_code == 503
