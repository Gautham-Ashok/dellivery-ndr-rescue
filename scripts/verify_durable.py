"""Opt-in combined check. Retains one isolated schema and one fictional sandbox NDR."""

import logging
import sys
from pathlib import Path
from uuid import uuid4

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import event, select
from sqlalchemy.orm import sessionmaker

from backend.app.core.config import Settings
from backend.app.db.session import build_engine
from backend.app.integrations.tms import TMSClient, TMSError
from backend.app.integrations.tms.writes import matches
from backend.app.models import Conversation, NDREvent, Operation, Shipment, Tenant, TimelineEvent
from backend.app.services.operations import Case, OperationService
from backend.app.services.protection import PayloadProtection
from scripts.verify_tms_writes import checks, create_once


def require(condition):
    if not condition:
        raise RuntimeError("Verification incomplete")


def create_verification_schema(conn):
    schema = "ndr_verify_" + uuid4().hex
    config = Config(str(Path(__file__).resolve().parents[1] / "backend/alembic.ini"))
    revisions = ScriptDirectory.from_config(config).walk_revisions()

    def scope(conn):
        conn.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        require(conn.exec_driver_sql("SELECT current_schemas(false)").scalar_one() == [schema])

    conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    scope(conn)
    with Operations.context(MigrationContext.configure(conn)):
        for revision in reversed(list(revisions)):
            revision.module.upgrade()
    return scope


def isolated_sessions(engine):
    # No fallback to application tables, even after a pool reconnect.
    with engine.begin() as conn:
        scope = create_verification_schema(conn)
    event.listen(engine, "begin", scope)
    print("Isolated verification schema committed")
    return sessionmaker(engine)


def create_case(sessions, client, awb, reason, request):
    ndr = client.get_ndr_by_awb(awb)
    shipment = client.get_shipment(awb)
    require(ndr.awb == shipment.awb == awb and ndr.reason_code == reason)
    require(not any(row.event == request.event for row in shipment.timeline))
    with sessions.begin() as db:
        tenant = Tenant(tenant_code=client.tenant_code, display_name="Synthetic verification")
        db.add(tenant)
        db.flush()
        parcel = Shipment(tenant_id=tenant.id, awb=awb, brand="Verification",
                          payment_mode=ndr.payment_mode.upper(), cod_amount=ndr.cod_amount)
        db.add(parcel)
        db.flush()
        report = NDREvent(shipment_id=parcel.id, tenant_id=tenant.id, external_ndr_id=ndr.ndr_id,
                          attempt_no=ndr.attempt_no, attempted_at=ndr.attempted_at, reason_code=reason)
        db.add(report)
        db.flush()
        chat = Conversation(shipment_id=parcel.id, ndr_id=report.id)
        db.add(chat)
        db.flush()
        return Case(tenant.id, parcel.id, chat.id)


def verify(sessions, client, settings):
    reason, request = checks()[0]
    awb = create_once(client, reason)
    require(awb is not None)
    print("Fresh synthetic creation verified")
    case = create_case(sessions, client, awb, reason, request)
    service = OperationService(sessions, client, settings)
    proposal = service.propose(case, request)
    with sessions() as db:
        chat = db.get(Conversation, case.conversation_id)
        require(chat.pending_confirmation_id == proposal and chat.pending_payload_ciphertext)
        context = service._context(case, awb, proposal, request.action)
        require(service._read(context, request.action, chat.pending_payload_ciphertext) == request)
    identifier = service.confirm(case, proposal, request, confirmed=True)
    with sessions() as db:
        op = db.scalars(select(Operation)).one()
        require(op.id == identifier and op.status == "pending")
        require(service._snapshot(case, awb, op) == request)
        key = op.idempotency_key
        require(key and db.get(Conversation, case.conversation_id).pending_payload_ciphertext is None)
    print("Encrypted proposal and committed operation verified")
    require(service.execute(case, identifier) == "succeeded")
    after = client.get_shipment(awb)
    require(matches(request, after) and sum(t.event == request.event for t in after.timeline) == 1)

    # A new service instance must use committed state alone.
    replay = OperationService(sessions, client, settings)
    attempts = client.request_count
    require(replay.confirm(case, proposal, request, confirmed=True) == identifier)
    require(replay.execute(case, identifier) == "succeeded")
    require(client.request_count == attempts)
    final = client.get_shipment(awb)
    require(matches(request, final) and sum(t.event == request.event for t in final.timeline) == 1)
    print("Remote bookings before/after replay: 1/1. Replay HTTP attempts: 0")
    with sessions() as db:
        op = db.scalars(select(Operation)).one()
        require(op.id == identifier and op.idempotency_key == key and op.status == "succeeded")
        events = db.scalars(select(TimelineEvent).order_by(TimelineEvent.occurred_at)).all()
        stages = [row.event_type for row in events]
        require(stages[:2] == ["confirmation_received", "operation_created"])
        require("write_attempted" in stages and stages[-1] in ("write_succeeded", "reconciliation_succeeded"))
        for row in events:
            require(row.operation_id == identifier and row.shipment_id == case.shipment_id
                    and row.conversation_id == case.conversation_id)
            summary = row.event_type.replace("_", " ").capitalize() + " for " + request.action
            if row.event_type == "confirmation_received":
                summary += f" on {request.date.isoformat()} ({request.slot} IST)"
            require(row.sanitized_summary == summary)
        print("Successful local operations: 1. Unchanged key. Safe timeline rows:", len(events))
        print("Write attempts:", stages.count("write_attempted"))


def main():
    if sys.argv[1:] != ["--live"]:
        print("Disabled. --live creates a Neon schema and one synthetic sandbox shipment.")
        return 2
    logging.disable(logging.CRITICAL)
    settings = Settings()
    protection = PayloadProtection(settings)
    probe = uuid4().bytes
    require(protection.open("check", protection.seal("check", probe)) == probe)
    engine = build_engine(settings)
    try:
        with TMSClient(settings=settings) as client:
            verify(isolated_sessions(engine), client, settings)
            print("Total HTTP attempts:", client.request_count)
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except TMSError as exc:
        print("Verification incomplete:", exc.category)
        sys.exit(1)
    except Exception:
        print("Verification incomplete. Check retained state before any new run.")
        sys.exit(1)
