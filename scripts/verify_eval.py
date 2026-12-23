"""Explicit live check. Only modify fresh, verified synthetic creation responses."""

import logging
import socket
import sys
import threading
import time
from contextlib import contextmanager
from uuid import uuid4

import httpx
import uvicorn
from sqlalchemy import select, update

from backend.app.agents.templates import say
from backend.app.core.config import Settings
from backend.app.core.identity import tenant_code
from backend.app.integrations.tms import TMSClient, TMSError
from backend.app.integrations.tms.writes import matches
from backend.app.main import create_app
from backend.app.models import Conversation, Message, Operation, Shipment, Tenant, TimelineEvent
from backend.app.services.protection import PayloadProtection
from scripts.verify_durable import isolated_sessions, require
from scripts.verify_tms_writes import checks, create_once

START = "/api/eval/conversations"


@contextmanager
def local_server(app):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        config = uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False, log_config=None)
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started or not thread.is_alive():
                    break
                time.sleep(0.05)
            require(server.started)
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=420) as http:
                yield http
        finally:
            server.should_exit = True
            thread.join(30)
            require(not thread.is_alive())
            print("Temporary Uvicorn stopped")


def post(http, path, payload, stage):
    response = http.post(path, json=payload)
    print(stage, "HTTP", response.status_code)
    require(response.status_code == 200)
    body = response.json()
    expected = {"conversation_id", "messages"} if path == START else {"messages"}
    require(set(body) == expected and isinstance(body["messages"], list))
    for item in body["messages"]:
        require(set(item) == {"text"} and isinstance(item["text"], str) and item["text"].strip())
    return body


def start(http, tms, settings):
    # Never use an AWB from the general feed, a command line or a failed creation.
    awb = create_once(tms, "CUSTOMER_NOT_REACHABLE")
    require(awb is not None)
    print("Fresh fictional NDR verified")
    result = post(http, START, {"awb": awb, "tms_api_key": settings.tms_api_key.get_secret_value()}, "Start")
    identifier = result["conversation_id"]
    require(isinstance(identifier, str) and identifier and len(result["messages"]) == 1)
    require(say("en", "CUSTOMER_NOT_REACHABLE") in result["messages"][0]["text"])
    return awb, f"{START}/{identifier}/messages"


def verify_booking(http, tms, settings, sessions):
    awb, path = start(http, tms, settings)
    request = checks()[0][1]
    day = request.date.isoformat()
    when = f"{day} (सुबह)"
    result = post(http, path, {"text": day + " सुबह"}, "Hindi proposal")
    require(result["messages"] == [{"text": say("hi", "reattempt", when=when)}])
    before = tms.get_shipment(awb)
    require(not matches(request, before) and not any(t.event == request.event for t in before.timeline))
    with sessions() as db:
        require(db.scalar(select(Operation.id)) is None)
        require(db.scalars(select(Conversation)).one().state == "awaiting_confirmation")
    print("Premature bookings: 0. Eligible IST date:", day, "morning")
    result = post(http, path, {"text": "हाँ"}, "Confirmation")
    require(result["messages"] == [{"text": say("hi", "ok_reattempt", when=when)}])
    after = tms.get_shipment(awb)
    require(matches(request, after) and sum(t.event == request.event for t in after.timeline) == 1)
    print("Verified date, slot and one new remote booking")
    require(post(http, path, {"text": "हाँ"}, "Duplicate confirmation")["messages"] == [])
    final = tms.get_shipment(awb)
    require(matches(request, final) and sum(t.event == request.event for t in final.timeline) == 1)
    with sessions() as db:
        op = db.scalars(select(Operation)).one()
        parcel = db.scalars(select(Shipment)).one()
        chat = db.scalars(select(Conversation)).one()
        require(parcel.awb == awb and db.get(Tenant, parcel.tenant_id).tenant_code == tms.tenant_code)
        require(op.conversation_id == chat.id and op.shipment_id == parcel.id and op.status == "succeeded")
        require(chat.state == "resolved" and chat.resolution_outcome == "reattempt" and chat.resolved_at)
        require(chat.language == "hi" and chat.first_contact_at and chat.first_response_at)
        replies = db.scalars(select(Message).filter_by(sender="assistant")).all()
        require(len(replies) == 3)
        events = db.scalars(select(TimelineEvent)).all()
        stages = [row.event_type for row in events]
        require({"ndr_received", "shipment_synchronized", "conversation_initialized",
                 "confirmation_received", "operation_created", "write_attempted"} <= set(stages))
        require(stages.count("write_succeeded") + stages.count("reconciliation_succeeded") == 1)
        for row in events:
            require(row.shipment_id == parcel.id and row.conversation_id == chat.id)
            summary = row.event_type.replace("_", " ").capitalize()
            if row.operation_id:
                require(row.operation_id == op.id)
                summary += " for reattempt"
            if row.event_type == "confirmation_received":
                summary += f" on {day} (morning IST)"
            require(row.sanitized_summary == summary)
        print("After replay: 1 booking, 1 local operation, resolved. Safe timeline rows:", len(events))
        print("Write attempts:", stages.count("write_attempted"))


def verify_stop(http, tms, settings, sessions):
    awb, path = start(http, tms, settings)
    require(not tms.get_shipment(awb).opted_out)
    for text in ("STOP", "yes"):
        require(post(http, path, {"text": text}, "Suppression")["messages"] == [])
    require(tms.get_shipment(awb).opted_out)
    with sessions() as db:
        chat = db.scalars(select(Conversation).join(Shipment, Shipment.id == Conversation.shipment_id)
                          .where(Shipment.awb == awb)).one()
        require(chat.resolution_outcome == "opt_out")
        op = db.scalars(select(Operation).filter_by(conversation_id=chat.id)).one()
        require(op.action_type == "opt_out" and op.status == "succeeded")
    print("STOP verified locally and remotely. Subsequent replies: 0")


def main():
    if sys.argv[1:] != ["--live"]:
        print("Disabled. --live creates a verification schema and two synthetic sandbox NDRs.")
        return 2
    logging.disable(logging.CRITICAL)
    settings = Settings(eval_enabled=True, polling_enabled=False, recovery_enabled=False,
                        reminders_enabled=False)
    require(settings.tms_api_key)
    tenant_code(settings, settings.tms_api_key.get_secret_value())
    protection = PayloadProtection(settings)
    probe = uuid4().bytes
    require(protection.open("eval", protection.seal("eval", probe)) == probe)
    app = create_app(settings)
    with app.state.database.new_session() as db:
        engine = db.get_bind()
    try:
        sessions = isolated_sessions(engine)
        with local_server(app) as http, TMSClient(settings=settings) as tms:
            for path in ("/health", "/health/ready"):
                response = http.get(path)
                print(path, response.status_code)
                require(response.status_code == 200)
            try:
                verify_booking(http, tms, settings, sessions)
                verify_stop(http, tms, settings, sessions)
            finally:
                # Only this fresh schema is reachable on the dedicated engine.
                with sessions.begin() as db:
                    db.execute(update(Tenant).where(Tenant.tenant_code == tms.tenant_code)
                               .values(credential_ciphertext=None, credential_expires_at=None))
                print("Verification credential copy cleared")
    finally:
        app.state.database.dispose()
    print("Live HTTP verification passed")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except TMSError as exc:
        print("Live verification incomplete:", exc.category)
        sys.exit(1)
    except Exception:
        print("Live verification incomplete. Inspect retained state before any new run.")
        sys.exit(1)
