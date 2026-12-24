from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from backend.app.models import Conversation, Message, Operation, Tenant
from backend.tests.test_customer import HEADERS, site, start, send


def login(client):
    assert client.post("/api/ops/session", json={"mode":"demo"}).status_code == 200


def listing(client, **filters):
    response = client.post("/api/ops/search", json=filters)
    assert response.status_code == 200
    return response.json()


def opened(client):
    chat = start(client).json()
    login(client)
    path = "/api/ops/cases/" + listing(client)["items"][0]["id"]
    return chat, path, client.get(path).json()


def test_workspace(site):
    client, run = site
    start(client)
    assert client.get("/api/ops/overview").status_code == 401
    assert client.post("/api/ops/session", json={"mode":"demo"}, headers={"Origin":"https://invalid.example"}).status_code == 403
    login(client)
    case = listing(client)["items"][0]
    path = "/api/ops/cases/" + case["id"]
    with TestClient(client.app, headers=HEADERS) as other:
        other.get("/api/customer/session")
        login(other)
        assert other.get(path).status_code == 404
        assert other.post(path+"/takeover", json={"version":1}).status_code == 404
        assert other.get("/api/ops/overview").json()["total"] == 0
        assert other.get("/api/ops/policy", params={"brand":case["brand"]}).status_code == 404
    with run.sessions.begin() as db:
        db.scalar(select(Tenant)).tenant_code = "another"
    assert client.get(path).status_code == 404


def test_privileged_access(site):
    client, run = site
    start(client)
    key = uuid4().hex
    run.settings.ops_access_key = SecretStr(key)
    assert client.post("/api/ops/session", json={"mode":"operator","password":"bad"}).status_code == 403
    response = client.post("/api/ops/session", json={"mode":"operator","password":key})
    assert key not in response.text and response.status_code == 200
    assert listing(client)["total"] == 0
    run.advance(7201)
    assert client.get("/api/ops/overview").status_code == 401


def test_metrics_and_search(site):
    client, run = site
    login(client)
    url = "/api/ops/overview"
    empty = client.get(url).json()
    assert empty["median_minutes"] is None and empty["rescue_rate"] is None
    chat = start(client).json()
    chat = send(client, chat, text="tomorrow morning").json()
    send(client, chat, choice="confirm")
    run.advance(600)
    another = start(client, previous=chat["demo"], reason="CUSTOMER_REFUSED").json()
    send(client, send(client, another, choice="return").json(), choice="confirm")
    start(client, previous=another["demo"], language="ta")
    summary = client.get(url).json()
    assert (summary["total"], summary["contacted"], summary["replied"], summary["resolved"]) == (3,3,2,2)
    scheduled = listing(client, status="resolved",reason="CUSTOMER_NOT_REACHABLE")["items"][0]
    timeline = client.get("/api/ops/cases/"+scheduled["id"]).json()["timeline"]
    assert timeline[0]["label"] == "delivery_failed" and timeline[-1]["label"] == "resolved"
    assert summary["rescued"] == 1 and summary["rescue_rate"] == 33.33
    assert summary["median_minutes"] == 65
    assert summary["cost_per_rescue"] is None
    with run.sessions.begin() as db:
        msg = db.scalar(select(Message))
        msg.model_name, msg.cost_inr = "mock", 0.15
    assert client.get(url).json()["cost_per_rescue"] == 0.15
    assert listing(client, status="resolved", size=1, page=2)["items"]
    assert listing(client, language="ta", payment="COD", owner="agent")["total"] == 1
    assert listing(client, start="2026-01-02")["total"] == 0
    assert listing(client, search=run.details["awb"])["total"] == 1
    assert run.details["awb"] not in str(summary) and run.key not in str(summary)


def test_control(site):
    client, run = site
    chat, path, detail = opened(client)
    chat = send(client, chat, text="tomorrow morning").json()
    assert client.post(path+"/takeover", json={"version":detail["version"]}).status_code == 409
    active = client.post(path+"/takeover", json={"version":chat["version"]}).json()
    assert active["owner"] == "human"
    with run.sessions() as db:
        record = db.scalar(select(Conversation))
        assert not record.pending_confirmation_id and not record.reminder_due_at
    chat = client.get("/api/customer/messages").json()
    chat = send(client, chat, text="yes").json()
    assert chat["messages"][-1]["sender"] == "customer" and not run.writes
    body = dict(client_id=str(uuid4()), version=chat["version"], text="Hello, how can I help?")
    for bad in ["Free delivery guaranteed", "Refund approved", "Flat 41 Secret Street"]:
        assert client.post(path+"/messages", json=dict(body,text=bad)).status_code == 422
    for _ in range(2):
        result = client.post(path+"/messages", json=body).json()
        assert sum(m["label"]=="human" for m in result["history"]) == 1
    assert client.get("/api/customer/messages").json()["messages"][-1]["sender"] == "human"
    released = client.post(path+"/release", json={"version":result["version"]}).json()
    assert released["owner"] == "agent"
    assert {"human_takeover","human_release","proposal_created"} <= {e["label"] for e in released["timeline"]}
    assert client.get("/api/ops/overview").json()["ever_human"] == 1


def test_stop_and_concurrent_takeover(site):
    client, run = site
    chat, path, data = opened(client)
    def claim(_):
        return client.post(path+"/takeover", json={"version":data["version"]}).status_code
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(claim, range(2)))
    assert sorted(results) == [200,409]
    send(client, chat, text="STOP")
    data = client.get(path).json()
    assert data["blocked"]
    assert client.post(path+"/messages", json=dict(version=data["version"], client_id=str(uuid4()), text="Hello")).status_code == 409


def test_review(site):
    client, run = site
    chat, path, _ = opened(client)
    send(client, chat, choice="support")
    assert listing(client,queue="review")["items"][0]["issue"] == "Support requested"
    with run.sessions.begin() as db:
        chat = db.scalar(select(Conversation))
        db.add(Operation(shipment_id=chat.shipment_id, conversation_id=chat.id, action_type="rto",
                         confirmation_id=uuid4(), idempotency_key=uuid4(), status="failed", error_category="auth"))
    assert listing(client,queue="review")["items"][0]["issue"] == "Write failed"
    with run.sessions.begin() as db:
        db.scalar(select(Operation)).status = "pending_reconciliation"
    assert listing(client,queue="review")["items"][0]["issue"] == "Reconciliation"


def test_policy(site):
    client, run = site
    chat, _, detail = opened(client)
    body = dict(brand=detail["brand"],languages=["hi"],actions=["rto"],tone="warm",reminder=12)
    assert client.patch("/api/ops/policy",json=body).status_code == 200
    current = start(client, previous=chat["demo"]).json()
    assert current["language"] == "hi" and current["choices"] == ["return","support"]
    assert "नमस्ते!" in current["messages"][0]["text"]
    assert send(client, current, text="Tomorrow morning").json()["human"]
    assert not run.writes
