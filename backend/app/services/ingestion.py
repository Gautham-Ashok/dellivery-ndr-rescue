"""Read the TMS before opening a short tenant-serialized database transaction."""

import re
from hashlib import sha256
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from ..core.identity import fingerprint, tenant_code
from ..integrations.tms import TMSClient
from ..integrations.tms.exceptions import ConfigurationError, InvalidResponseError, NotFoundError
from ..integrations.tms.writes import ACTIONS
from ..models import BrandConfig, Conversation, NDREvent, OptOut, Shipment, TimelineEvent
from .identity import IdentityService
from .operations import Case, OperationError

_DEVELOPMENT = object()


def utcnow():
    return datetime.now(UTC)


@dataclass(frozen=True)
class Policy:
    tone: str
    actions: frozenset[str]
    languages: tuple[str, ...]
    reminder_minutes: int | None


def policy_name(brand, workspace):
    # Reserve a distinct namespace for each browser's synthetic brand settings.
    if workspace:
        return "~demo:" + sha256(workspace + brand.encode()).hexdigest()
    if brand.startswith("~demo:"):
        raise InvalidResponseError()
    return brand


def policy_for(db, tenant_id, brand, settings, *, pilot_chat=False, workspace=None):
    name = policy_name(brand, workspace)
    row = db.scalar(select(BrandConfig).filter_by(tenant_id=tenant_id, brand=name))
    if row is None:
        if pilot_chat:
            # The authenticated sandbox chat supports the five documented actions.
            return Policy("neutral", frozenset(ACTIONS), ("en", "hinglish", "hi", "ta"),
                          settings.reminder_delay_minutes)
        return Policy("neutral", frozenset({"opt_out"}), ("en", "hi", "ta"), None)
    delay = row.reminder_delay_minutes
    return Policy(row.tone, frozenset(row.allowed_actions).intersection(ACTIONS) | {"opt_out"},
                  tuple(row.supported_languages),
                  settings.reminder_delay_minutes if delay is None else delay)


@dataclass(frozen=True)
class Intake:
    case: Case | None
    policy: Policy
    language: str | None
    created: bool
    suppressed: bool
    initial_contact_candidate: bool


class IngestionService:
    def __init__(self, sessions, settings, clock=utcnow, client_factory=TMSClient):
        self.sessions = sessions
        self.settings = settings
        self.clock = clock
        self.client_factory = client_factory
        self.identity = IdentityService(sessions, settings, clock)

    def key(self, supplied=_DEVELOPMENT):
        key = self.settings.tms_api_key if supplied is _DEVELOPMENT else supplied
        if isinstance(key, str):
            key = SecretStr(key)
        if not isinstance(key, SecretStr):
            raise ConfigurationError()
        tenant_code(self.settings, key.get_secret_value())  # Require HMAC before any request.
        return key

    def ingest_by_awb(self, awb: str, tms_api_key=_DEVELOPMENT) -> Intake:
        key = self.key(tms_api_key)
        with self.client_factory(settings=self.settings, api_key=key) as client:
            event = client.get_ndr_by_awb(awb)
            self.identity.purge_expired()
            return self._ingest(client, key, event)

    def _ingest(self, client, key, event):
        if event.status is not None and event.status.lower() != "open":
            raise NotFoundError()
        details = client.get_shipment(event.awb)
        if (details.brand != event.brand or not event.brand.strip()
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", event.reason_code)
                or len(event.ndr_id) > 100):
            raise InvalidResponseError()
        phone = event.customer.phone
        customer = fingerprint(self.settings, client.tenant_code, phone.get_secret_value() if phone else None)
        try:
            with self.sessions.begin() as db:
                tenant = self.identity.bind_validated(db, client.tenant_code, key)
                return self._persist(db, tenant, event, details, customer)
        except SQLAlchemyError:
            raise OperationError("intake_storage") from None

    def _persist(self, db, tenant, event, details, customer):
        policy = policy_for(db, tenant.id, event.brand, self.settings)
        language = event.customer.preferred_language
        if not language or not re.fullmatch(r"[a-zA-Z-]{2,16}", language):
            language = None
        parcel = db.scalar(select(Shipment).filter_by(tenant_id=tenant.id, awb=event.awb)
                           .with_for_update())
        if parcel is None:
            parcel = Shipment(tenant_id=tenant.id, awb=event.awb, brand=event.brand)
            db.add(parcel)
        elif parcel.brand != event.brand or (parcel.customer_fingerprint and customer
                                             and parcel.customer_fingerprint != customer):
            raise InvalidResponseError()
        mode = details.payment_mode.upper()
        if mode not in ("COD", "PREPAID", "PREPAID_PENDING"):
            raise InvalidResponseError()
        parcel.payment_mode = "COD" if mode == "COD" else "PREPAID"
        parcel.cod_amount = details.cod_amount
        parcel.preferred_language = language
        parcel.customer_fingerprint = customer or parcel.customer_fingerprint
        parcel.status = {"REATTEMPT_SCHEDULED": "scheduled", "RTO_CONFIRMED": "returned",
                         "DELIVERED": "delivered", "CLOSED": "closed"}.get(details.status.upper(), "open")
        db.flush()
        report = db.scalar(select(NDREvent).filter_by(tenant_id=tenant.id, external_ndr_id=event.ndr_id))
        if report is None:
            report = NDREvent(tenant_id=tenant.id, shipment_id=parcel.id, external_ndr_id=event.ndr_id,
                              reason_code=event.reason_code, attempt_no=event.attempt_no,
                              attempted_at=event.attempted_at, ingested_at=self.clock(), processing_status="processed")
            db.add(report)
            db.flush()
        elif (report.shipment_id != parcel.id or report.attempt_no != event.attempt_no
              or report.attempted_at != event.attempted_at):
            raise InvalidResponseError()
        chat = db.scalar(select(Conversation).filter_by(ndr_id=report.id).with_for_update())
        identity = parcel.customer_fingerprint
        local = identity and db.scalar(select(OptOut.id).filter_by(
            tenant_id=tenant.id, customer_fingerprint=identity))
        previous_stop = db.scalar(select(Conversation.id).filter_by(
            shipment_id=parcel.id, resolution_outcome="opt_out"))
        if (details.opted_out or previous_stop) and identity and not local:
            db.add(OptOut(tenant_id=tenant.id, shipment_id=parcel.id, customer_fingerprint=identity,
                          source="tms", sync_status="synced"))
        if chat is None and (local or previous_stop or details.opted_out):
            if not db.scalar(select(TimelineEvent.id).filter_by(
                    shipment_id=parcel.id, event_type="customer_suppressed")):
                db.add(TimelineEvent(shipment_id=parcel.id, event_type="customer_suppressed",
                                     sanitized_summary="Customer suppressed", occurred_at=self.clock()))
            return Intake(None, policy, language, False, True, False)
        created = chat is None
        if created:
            chat = Conversation(shipment_id=parcel.id, ndr_id=report.id, language=language)
            db.add(chat)
            db.flush()
        case = Case(tenant.id, parcel.id, chat.id)

        def record(stage):
            db.add(TimelineEvent(shipment_id=parcel.id, conversation_id=chat.id, event_type=stage,
                                 sanitized_summary=stage.replace("_", " ").capitalize(),
                                 occurred_at=self.clock()))

        if created:
            for stage in ("ndr_received", "shipment_synchronized", "conversation_initialized"):
                record(stage)
        if (details.opted_out or previous_stop or local) and chat.state != "resolved":
            chat.state, chat.resolution_outcome = "resolved", "opt_out"
            chat.resolved_at = self.clock()
            chat.reminder_due_at = chat.pending_payload_ciphertext = None
            chat.proposed_action = chat.pending_confirmation_id = None
            record("customer_suppressed")
        suppressed = bool(details.opted_out or previous_stop or local or not customer)
        latest = db.scalar(select(NDREvent.id).filter_by(shipment_id=parcel.id)
                           .order_by(NDREvent.attempted_at.desc(), NDREvent.attempt_no.desc(),
                                     NDREvent.external_ndr_id.desc()).limit(1))
        candidate = (created and not suppressed and chat.owner == "agent" and chat.state == "open"
                     and latest == report.id and parcel.status == "open")
        return Intake(case, policy, chat.language, created, suppressed, candidate)
