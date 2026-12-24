"""Short database-only chat transitions. All senders share the conversation lock."""

from datetime import timedelta

from sqlalchemy import func, select

from ..core.identity import IdentityError
from ..integrations.tms.exceptions import TMSError
from ..models import Conversation, Message, NDREvent, OptOut, Shipment, Tenant
from ..services.operations import Case, OperationError
from ..services.protection import ProtectionError
from .templates import say


def lock_chat(db, identifier):
    tenant = db.scalar(select(Tenant.id).join(Shipment, Shipment.tenant_id == Tenant.id)
                       .join(Conversation, Conversation.shipment_id == Shipment.id)
                       .where(Conversation.id == identifier).with_for_update(of=Tenant))
    if not tenant:
        raise OperationError("unknown_conversation")
    chat, parcel = db.execute(select(Conversation, Shipment).join(Shipment, Conversation.shipment_id == Shipment.id)
                              .where(Conversation.id == identifier, Shipment.tenant_id == tenant)
                              .with_for_update()).one()
    return Case(tenant, parcel.id, identifier), chat, parcel


def suppressed(db, chat, parcel):
    return (not parcel.customer_fingerprint or chat.resolution_outcome == "opt_out"
            or db.scalar(select(OptOut.id).filter_by(tenant_id=parcel.tenant_id,
                         customer_fingerprint=parcel.customer_fingerprint)) is not None)


def latest(db, chat):
    return chat.ndr_id == db.scalar(select(NDREvent.id).filter_by(shipment_id=chat.shipment_id)
                                    .order_by(NDREvent.attempted_at.desc(), NDREvent.attempt_no.desc(),
                                              NDREvent.external_ndr_id.desc()).limit(1))


def save(db, chat, sender, display, now, external_id=None):
    last = db.scalar(select(func.max(Message.sequence_no)).filter_by(conversation_id=chat.id))
    db.add(Message(conversation_id=chat.id, sequence_no=(last or 0) + 1, language=chat.language,
                   sender=sender, masked_text=display, sent_at=now, external_message_id=external_id))
    chat.last_activity_at = now


def reply(db, chat, text, now, *, masked=None):
    save(db, chat, "assistant", masked or text, now)
    return {"messages": [{"text": text}]}


def clear(chat):
    chat.pending_payload_ciphertext = chat.pending_confirmation_id = chat.proposed_action = None


def resolve(chat, outcome, now):
    clear(chat)
    chat.state, chat.resolution_outcome, chat.resolved_at = "resolved", outcome, now
    chat.reminder_due_at = None


def handoff(chat, now):
    clear(chat)
    chat.owner, chat.state, chat.handed_off_at = "human", "handed_off", now
    chat.reminder_due_at = None


def minutes(value, default):
    return timedelta(minutes=default if value is None else value)


class Reminders:
    def __init__(self, intake, stop=None):
        self.intake = intake
        self.stop = stop

    def _remote(self, identifier, awb):
        key = self.intake.identity.for_conversation(identifier)
        with self.intake.client_factory(settings=self.intake.settings, api_key=key,
                                        background=True) as client:
            return client.get_shipment(awb)

    def process(self, limit=25):
        now = self.intake.clock()
        with self.intake.sessions() as db:
            due = db.execute(select(Conversation.id, Conversation.reminder_sent_at, Shipment.awb)
                .join(Shipment, Conversation.shipment_id == Shipment.id).where(
                Conversation.reminder_due_at <= now, Conversation.state == "awaiting_reply",
                Conversation.owner == "agent", Conversation.first_response_at.is_(None))
                .order_by(Conversation.reminder_due_at, Conversation.id).limit(limit)).all()
        results = []
        for identifier, sent_at, awb in due:
            if self.stop and self.stop.is_set():
                break
            remote = None
            if not sent_at:
                try:
                    remote = self._remote(identifier, awb)
                except TMSError:
                    # Retry without sending if current eligibility cannot be verified.
                    continue
                except (IdentityError, ProtectionError):
                    pass  # No usable credential. Transfer to the desk under lock.
            with self.intake.sessions.begin() as db:
                _, chat, parcel = lock_chat(db, identifier)
                if not chat.reminder_due_at or chat.reminder_due_at > now:
                    continue
                if (chat.owner != "agent" or chat.state != "awaiting_reply" or chat.resolved_at
                        or parcel.status != "open"
                        or chat.first_response_at or not chat.first_contact_at
                        or suppressed(db, chat, parcel) or not latest(db, chat)):
                    chat.reminder_due_at = None
                    continue
                if chat.reminder_sent_at:
                    handoff(chat, now)
                    chat.resolution_outcome = "no_reply"
                elif not remote or parcel.awb != awb:
                    handoff(chat, now)
                elif remote.opted_out:
                    db.add(OptOut(tenant_id=parcel.tenant_id, shipment_id=parcel.id,
                                  customer_fingerprint=parcel.customer_fingerprint,
                                  source="tms", sync_status="synced"))
                    resolve(chat, "opt_out", now)
                elif remote.status.upper() in ("REATTEMPT_SCHEDULED", "DELIVERED", "RTO_CONFIRMED", "CLOSED"):
                    chat.reminder_due_at = None
                else:
                    chat.reminder_sent_at = now
                    chat.reminder_due_at = now + minutes(self.intake.settings.handoff_delay_minutes, 60)
                    result = reply(db, chat, say(chat.language, "reminder"), now)
                    results.append({"conversation_id": str(identifier), **result})
        return results
