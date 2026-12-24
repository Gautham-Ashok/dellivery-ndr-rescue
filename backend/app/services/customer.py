"""One active demo per browser. Authorization never comes from a URL or an AWB."""
import re
from datetime import timedelta

import sqlalchemy as sa
from fastapi import HTTPException

from ..agents.date_parser import date_problem
from ..agents.turns import suppressed
from ..db.base import Base
from ..integrations.tms.writes import IST
from ..models import Conversation, Message, Operation, Shipment
from ..models.common import UTCDateTime
from ..schemas.customer import Bubble, Chat, Summary
from .operations import Case, OperationService

# Operational records have a separate registry from the original domain schema.
demos = sa.Table(
    "customer_demos", sa.MetaData(),
    sa.Column("request_id", sa.Uuid, primary_key=True),
    sa.Column("browser", sa.LargeBinary, nullable=False),
    sa.Column("created", UTCDateTime(), nullable=False),
    sa.Column("conversation_id", sa.Uuid, sa.ForeignKey(Base.metadata.tables["conversations"].c.id,
                                                      ondelete="RESTRICT"), unique=True),
)
TTL = timedelta(hours=2)
COMMANDS = {"schedule": "reschedule", "address": "change address", "pay": "pay online",
            "return": "return the parcel", "support": "human", "confirm": "yes",
            "change": "no", "morning": "morning", "afternoon": "afternoon", "evening": "evening"}


def current(db, browser, now):
    return db.execute(sa.select(demos).where(demos.c.browser == browser, demos.c.created > now - TTL)
                      .order_by(demos.c.created.desc()).limit(1)).first()


def reserve(bot, browser, body):
    with bot.sessions.begin() as db:
        if db.get_bind().dialect.name == "postgresql":
            db.execute(sa.text("SELECT pg_advisory_xact_lock(81810042)"))
        now = bot.clock()
        last = current(db, browser, now)
        if last and last.request_id == body.request_id:
            if not last.conversation_id:
                raise HTTPException(409, "uncertain")
            return False
        if body.previous != (last.request_id if last else None):
            raise HTTPException(409, "stale")
        # A lost response must never cause a second automatic creation.
        if db.scalar(sa.select(demos.c.request_id).where(demos.c.request_id == body.request_id)):
            raise HTTPException(409, "stale")
        recent = sa.select(sa.func.count()).select_from(demos).where(
            demos.c.created > now - timedelta(minutes=1))
        if db.scalar(recent) >= 10 or db.scalar(recent.where(demos.c.browser == browser)) >= 5:
            raise HTTPException(429, "limit")
        if last and not last.conversation_id and now - last.created < timedelta(minutes=2):
            raise HTTPException(409, "uncertain")
        created = max(now, last.created + timedelta(microseconds=1)) if last else now
        db.execute(demos.insert().values(browser=browser, request_id=body.request_id, created=created))
        return True


def start_demo(bot, browser, body):
    key = bot.intake.key()
    with bot.intake.client_factory(settings=bot.settings, api_key=key) as client:
        if not reserve(bot, browser, body):
            return
        try:
            event = client.create_demo(body.reason, body.language)
            if not event:
                raise ValueError
            intake = bot.intake._ingest(client, key, event)
            if not intake.case or intake.suppressed:
                raise ValueError
            bot.greet(intake, body.language)
            with bot.sessions.begin() as db:
                db.execute(demos.update().where(demos.c.request_id == body.request_id,
                                                demos.c.browser == browser)
                           .values(conversation_id=intake.case.conversation_id))
        except Exception:
            raise HTTPException(409, "uncertain") from None


def options(db, bot, chat, parcel, status, draft):
    if status == "confirming":
        return ["confirm", "change", "support"]
    if status != "active":
        return []
    if chat.proposed_action == "reattempt":
        if draft.get("waiting") == "slot":
            return ["morning", "afternoon", "evening", "change", "support"]
        now = bot.clock()
        today = now.astimezone(IST).date()
        days = [(today + timedelta(days=n)).isoformat() for n in range(4)]
        return [d for d in days if not date_problem(d, now)] + ["change", "support"]
    if chat.proposed_action == "address_update":
        return ["change", "support"]
    allowed = bot._policy(db, parcel).actions
    actions = {"schedule": "reattempt", "address": "address_update", "return": "rto"}
    if parcel.payment_mode == "COD":
        actions["pay"] = "prepaid"
    first = {"ADDRESS_ISSUE": "address", "CUSTOMER_REFUSED": "return",
             "COD_NOT_READY": "pay"}.get(chat.ndr.reason_code, "schedule")
    keys = [k for k, action in actions.items() if action in allowed]
    return sorted(keys, key=lambda k: k != first) + ["support"]


def bubble(row):
    customer = row.sender == "customer"
    choice = row.masked_text[7:] if customer and row.masked_text.startswith("choice:") else None
    return Bubble(sequence=row.sequence_no, sender=row.sender, language=row.language or "en",
                  at=row.sent_at, client_id=row.external_message_id if customer else None,
                  choice=choice, text=None if choice else row.masked_text)


def snapshot(bot, demo):
    with bot.sessions() as db:
        chat, parcel = db.execute(sa.select(Conversation, Shipment).join(
            Shipment, Conversation.shipment_id == Shipment.id)
            .where(Conversation.id == demo.conversation_id)
            .options(sa.orm.joinedload(Conversation.ndr))).one()
        case = Case(parcel.tenant_id, parcel.id, chat.id)
        op = db.scalar(sa.select(Operation).filter_by(conversation_id=chat.id)
                       .order_by(Operation.created_at.desc()).limit(1))
        status = "active"
        if suppressed(db, chat, parcel):
            status = "opt_out"
        elif chat.state == "resolved":
            status = chat.resolution_outcome
        elif op and op.status == "pending_reconciliation":
            status = "review"
        elif op and op.status in ("pending", "processing"):
            status = "processing"
        elif chat.owner == "human":
            status = "failed" if op and op.status == "failed" else "human"
        elif chat.pending_confirmation_id:
            status = "confirming"

        draft, date, slot, address_hint = {}, None, None, None
        if status == "confirming" or (status == "active" and chat.proposed_action == "reattempt") or status == "reattempt":
            # Only decrypt locally. Never perform a TMS read for a poll.
            with bot.intake.client_factory(settings=bot.settings, api_key=bot.intake.key()) as client:
                service = OperationService(bot.sessions, client, bot.settings, bot.clock)
                if status == "reattempt":
                    request = service._snapshot(case, parcel.awb, op)
                    date, slot = request.date.isoformat(), request.slot
                else:
                    _, draft, _ = bot._load(service, case, parcel, chat)
                    date, slot = draft.get("date"), draft.get("slot")
                    if chat.proposed_action == "address_update":
                        address_hint = (draft["line1"][:1] + "••• · " + draft["landmark"][:1] + "••• · "
                                        + draft["city"][:1] + "••• · PIN ••••" + draft["pincode"][-2:])
        messages = db.scalars(sa.select(Message).filter_by(conversation_id=chat.id)
                              .order_by(Message.sequence_no.desc()).limit(120)).all()
        mode = "PREPAID_PENDING" if status == "prepaid" else parcel.payment_mode
        summary = Summary(reference="•••• " + parcel.awb[-4:] if len(parcel.awb) > 4 else "••••",
                          brand=parcel.brand if re.fullmatch(r"[\w &.-]{1,60}", parcel.brand) else "—",
                          reason=chat.ndr.reason_code, payment=mode,
                          updated=chat.last_activity_at, date=date, slot=slot, address_hint=address_hint)
        return Chat(demo=demo.request_id, version=chat.version, language=chat.language,
                    status=status, human=chat.owner == "human", shipment=summary,
                    handling=chat.owner == "human" and chat.state == "awaiting_reply",
                    languages=list(bot._policy(db, parcel).languages),
                    ended=chat.state == "resolved" or status == "opt_out",
                    choices=options(db, bot, chat, parcel, status, draft),
                    proposal=chat.proposed_action if status == "confirming" else None,
                    messages=[bubble(m) for m in reversed(messages)],
                    payment_available=status == "prepaid" and bool(bot.settings.payment_link_host))
