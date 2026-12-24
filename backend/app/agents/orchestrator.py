"""Synchronous chat API. Network work happens between short, committed turns."""
import json
import re
from contextlib import ExitStack
from dataclasses import replace
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select

from ..core.identity import IdentityError
from ..integrations.tms.exceptions import TMSError
from ..integrations.tms.writes import AddressUpdate, Prepaid, RTO, Reattempt
from ..models import Message, Operation, OptOut, TimelineEvent
from ..services.desk import safe_phrase
from ..services.ingestion import IngestionService, policy_for
from ..services.operations import OperationError, OperationService
from ..services.privacy import redact
from ..services.protection import ProtectionError
from .address_parser import merge_address, missing
from .date_parser import alternatives, date_problem
from .intents import Intent, indirect, interpret, stop_requested
from .openai_interpreter import Interpreter, eligible
from .templates import LANG, TEXT, say
from .turns import clear, handoff, latest, lock_chat, minutes, reply, resolve, save, suppressed


def silent():
    return {"messages": []}


def when(lang, request):
    if isinstance(request, Reattempt):
        return f"{request.date.isoformat()} ({say(lang, request.slot)})"
    return ""


class Orchestrator:
    def __init__(self, intake: IngestionService, interpreter=None):
        self.intake = intake
        self.sessions = intake.sessions
        self.clock = intake.clock
        self.settings = intake.settings
        self.workspace = None
        self.protection = intake.identity.protection
        self.interpreter = interpreter or Interpreter(self.sessions, self.settings)

    def start_conversation(self, awb, tms_api_key):
        result = self.intake.ingest_by_awb(awb, tms_api_key)
        return self.greet(result)

    def greet(self, result, language=None):
        if result.case is None:
            return {"conversation_id": None, "messages": []}
        identifier = result.case.conversation_id
        response = {"conversation_id": str(identifier), "messages": []}
        with self.sessions.begin() as db:
            _, chat, parcel = lock_chat(db, identifier)
            if (chat.first_contact_at or chat.state != "open" or chat.owner != "agent"
                    or result.suppressed or suppressed(db, chat, parcel)
                    or parcel.status != "open" or not latest(db, chat)):
                return response
            if language:
                chat.language = language
            policy = self._policy(db, parcel)
            unknown = chat.language not in LANG
            if unknown:
                chat.language = "en"
            if policy.languages and chat.language not in policy.languages:
                chat.language = next((lang for lang in policy.languages if lang in LANG), "en")
            reason = chat.ndr.reason_code
            text = say(chat.language, reason if reason in TEXT and reason.isupper() else "help")
            if policy.tone in ("warm", "formal"):
                greetings = {"en": ("Hi there!", "Hello."), "hi": ("नमस्ते!", "नमस्कार।"),
                             "ta": ("வணக்கம்!", "வணக்கம்."), "hinglish": ("Hi!", "Namaste.")}
                text = greetings[chat.language][int(policy.tone == "formal")] + " " + text
            if unknown:
                text += " Reply in your language."
            if re.fullmatch(r"[A-Za-z][A-Za-z &-]{1,39}", parcel.brand):
                text = f"{parcel.brand} · {text}"
            now = self.clock()
            chat.state, chat.first_contact_at = "awaiting_reply", now
            delay = policy.reminder_minutes
            chat.reminder_due_at = now + minutes(
                self.settings.reminder_delay_minutes if delay is None else delay, 30)
            response.update(reply(db, chat, text, now))
        return response

    def take_over(self, conversation_id):
        with self.sessions.begin() as db:
            _, chat, _ = lock_chat(db, UUID(str(conversation_id)))
            if chat.state != "resolved":
                handoff(chat, self.clock())

    def return_to_agent(self, conversation_id):
        with self.sessions.begin() as db:
            _, chat, parcel = lock_chat(db, UUID(str(conversation_id)))
            if chat.state == "handed_off" and not suppressed(db, chat, parcel):
                clear(chat)
                chat.owner, chat.state, chat.resolution_outcome = "agent", "awaiting_reply", None

    def _draft(self, chat, kind, data):
        clear(chat)
        chat.proposed_action = kind
        chat.pending_payload_ciphertext = self.protection.seal(
            f"draft/{chat.id}/{kind}", json.dumps(data).encode())

    def _load(self, service, case, parcel, chat):
        if chat.pending_confirmation_id:
            request = service.pending_request(case, parcel, chat)
            return request.action, request.model_dump(mode="json"), request
        if chat.pending_payload_ciphertext:
            kind = chat.proposed_action
            payload = self.protection.open(f"draft/{chat.id}/{kind}", chat.pending_payload_ciphertext)
            return kind, json.loads(payload), None
        return None, {}, None

    def _policy(self, db, parcel):
        return policy_for(db, parcel.tenant_id, parcel.brand, self.settings,
                          pilot_chat=True, workspace=self.workspace)

    def _offer(self, db, service, case, chat, parcel, request):
        policy = self._policy(db, parcel)
        if request.action not in policy.actions or (isinstance(request, Prepaid) and parcel.payment_mode != "COD"):
            handoff(chat, self.clock())
            return reply(db, chat, say(chat.language, "human"), self.clock())
        service.propose(case, request, transaction=db)
        db.add(TimelineEvent(shipment_id=parcel.id, conversation_id=chat.id,
                             event_type="proposal_created", occurred_at=self.clock(),
                             sanitized_summary="Proposed " + request.action))
        pin = "**" + request.pincode[-2:] if isinstance(request, AddressUpdate) else ""
        prompt = say(chat.language, request.action, when=when(chat.language, request), pin=pin)
        masked = {"en": "Use the corrected address and landmark? Please confirm.",
                  "hinglish": "Naya pata aur landmark use karein? Confirm kijiye.",
                  "hi": "नया पता और निशानी रखें? पुष्टि करें।",
                  "ta": "புதிய முகவரி மற்றும் அடையாளத்தைப் பயன்படுத்தலாமா?"}
        return reply(db, chat, prompt, self.clock(), masked=masked[chat.language] if pin else None)

    def handle_message(self, conversation_id, text, *, external_id=None, expected_version=None,
                       choice=None):
        identifier = UUID(str(conversation_id))
        with ExitStack() as stack:
            try:
                key = self.intake.identity.for_conversation(identifier)
                client = stack.enter_context(self.intake.client_factory(settings=self.settings, api_key=key))
                service = OperationService(self.sessions, client, self.settings, self.clock)
            except (IdentityError, ProtectionError, TMSError):
                service = None
            with self.sessions.begin() as db:
                case, chat, parcel = lock_chat(db, identifier)
                now = self.clock()
                if external_id and db.scalar(select(Message.id).filter_by(
                        conversation_id=identifier, external_message_id=external_id)):
                    return silent()
                if stop_requested(text):
                    if chat.resolution_outcome == "opt_out":
                        return silent()
                    save(db, chat, "customer", "STOP", now, external_id)
                    chat.first_response_at = chat.first_response_at or now
                    fp = parcel.customer_fingerprint
                    if not service or not fp:
                        if fp and not suppressed(db, chat, parcel):
                            db.add(OptOut(tenant_id=case.tenant_id, shipment_id=parcel.id,
                                          customer_fingerprint=fp, source="customer"))
                        resolve(chat, "opt_out", now)
                        return silent()
                    op_id = service.stop(case, fp, transaction=db)
                    work = ("stop", op_id)
                else:
                    if expected_version is not None and chat.version != expected_version:
                        raise OperationError("stale_turn")
                    if external_id and db.scalar(select(func.count(Message.id)).filter_by(
                            conversation_id=identifier, sender="customer")) >= 50:
                        raise OperationError("turn_limit")
                    if suppressed(db, chat, parcel) or chat.state == "resolved":
                        return silent()
                    if chat.owner != "agent":
                        chat.first_response_at = chat.first_response_at or now
                        display = text if self.workspace and safe_phrase(text) else redact(text).display
                        save(db, chat, "customer", display, now, external_id)
                        return silent()
                    parsed = interpret(text, chat.language, now)
                    languages = self._policy(db, parcel).languages
                    if choice or parsed.language not in languages:
                        # Localized buttons send canonical text through the normal parser.
                        parsed = replace(parsed, language=chat.language if chat.language in languages
                                         else next((v for v in languages if v in LANG), "en"))
                    # Even turns at the same timestamp invalidate in-flight inference.
                    chat.version += 1
                    chat.language = parsed.language
                    chat.first_response_at = chat.first_response_at or now
                    chat.reminder_due_at = None
                    display = "choice:" + choice if choice else redact(text).display
                    save(db, chat, "customer", display, now, external_id)
                    if not service or not latest(db, chat):
                        handoff(chat, now)
                        return reply(db, chat, say(chat.language, "failure"), now)
                    if (chat.proposed_action or "").startswith("run:"):
                        # A process may have stopped between durable completion and chat delivery.
                        op = service._operation(db, case, UUID(chat.proposed_action[4:]))
                        if op.status in ("pending", "processing") and not op.review_required:
                            return silent()
                        return self._complete(db, service, case, chat, parcel, op)
                    try:
                        context = eligible(self.settings, chat, parsed, text)
                        if context:
                            # Invalidate before releasing the lock. A concurrent yes must
                            # never confirm the proposal that is being corrected.
                            kind, data, _ = self._load(service, case, parcel, chat)
                            clear(chat)
                            chat.state = "awaiting_reply"
                            db.flush()
                            local = indirect(parsed, text, now)
                            work = "interpret", (context, chat.version, kind, data, now, local)
                        else:
                            if chat.proposed_action != "address_update" and chat.ndr.reason_code != "ADDRESS_ISSUE":
                                parsed = indirect(parsed, text, now)
                            work = self._turn(db, service, case, chat, parcel, parsed, text)
                    except (OperationError, ProtectionError):
                        handoff(chat, now)
                        return reply(db, chat, say(chat.language, "failure"), now)
                    if isinstance(work, dict):
                        return work
            # No request, retry wait or remote validation inside a transaction.
            kind, value = work
            if kind == "interpret":
                return self._assisted(service, case, *value)
            if kind == "address":
                return self._check_address(service, case, *value)
            service.execute(case, value)
            if kind == "stop":
                return silent()
            return self.finish(service, case, value)

    def _assisted(self, service, case, context, version, kind, data, now, local):
        suggestion = self.interpreter.suggest(context, now)
        # Do not present a model proposal that contradicts locally extracted details.
        if suggestion and local.intent in (Intent.RESCHEDULE, Intent.SWITCH_PREPAID):
            if (suggestion.intent != local.intent or (local.day and suggestion.day != local.day)
                    or (local.slot and suggestion.slot != local.slot)):
                suggestion = None
        with self.sessions.begin() as db:
            current, chat, parcel = lock_chat(db, case.conversation_id)
            if (current != case or chat.version != version or chat.owner != "agent"
                    or chat.state != "awaiting_reply" or parcel.status != "open"
                    or suppressed(db, chat, parcel) or not latest(db, chat)):
                return silent()
            if not suggestion or suggestion.intent not in (
                    Intent.RESCHEDULE, Intent.SWITCH_PREPAID, Intent.HUMAN_REQUEST):
                return reply(db, chat, say(chat.language, "help"), self.clock())
            try:
                if kind == "reattempt" and suggestion.intent == Intent.RESCHEDULE:
                    self._draft(chat, kind, data)
                return self._turn(db, service, case, chat, parcel, suggestion, "")
            except (OperationError, ProtectionError, ValidationError):
                handoff(chat, self.clock())
                return reply(db, chat, say(chat.language, "failure"), self.clock())

    def _turn(self, db, service, case, chat, parcel, parsed, text):
        now, lang, intent = self.clock(), chat.language, parsed.intent

        def ask(key):
            return reply(db, chat, say(lang, key), now)

        kind, data, pending = self._load(service, case, parcel, chat)
        if intent == Intent.CONFIRM and pending:
            policy = self._policy(db, parcel)
            if pending.action not in policy.actions:
                handoff(chat, now)
                return ask("human")
            if isinstance(pending, Reattempt) and date_problem(pending.date.isoformat(), now):
                clear(chat)
                chat.state = "awaiting_reply"
                return reply(db, chat, say(lang, "invalid_date") + " — " + alternatives(now), now)
            operation = service.confirm(case, chat.pending_confirmation_id, pending,
                                        confirmed=True, transaction=db)
            chat.proposed_action = "run:" + operation.hex
            return "execute", operation

        # Non-affirmative turns cannot leave an earlier proposal executable.
        clear(chat)
        chat.state = "awaiting_reply"
        if intent == Intent.ABUSE:
            resolve(chat, "close_politely", now)
            return ask("close")
        if intent == Intent.HUMAN_REQUEST:
            handoff(chat, now)
            return ask("human")
        if intent in (Intent.OFF_TOPIC, Intent.DISCOUNT_REQUEST, Intent.REFUND_REQUEST):
            topic = "redirect" if intent == Intent.OFF_TOPIC else "policy"
            if kind == "redirected" and data.get("topic") == topic:
                handoff(chat, now)
                return ask("human")
            self._draft(chat, "redirected", {"topic": topic})
            return ask(topic)
        if intent == Intent.LANGUAGE_CHANGE:
            if pending:
                return self._offer(db, service, case, chat, parcel, pending)
            if kind:
                self._draft(chat, kind, data)
            return ask(data.get("waiting", "help"))
        if intent == Intent.REJECT:
            return ask("help")
        if intent == Intent.DISPUTE and kind != "disputed":
            self._draft(chat, "disputed", {})
            return ask("dispute")
        if intent in (Intent.REQUEST_RETURN, Intent.DISPUTE):
            reason = "Customer confirmed order not placed" if kind == "disputed" else "Customer confirmed refusal"
            return self._offer(db, service, case, chat, parcel, RTO(reason=reason))
        if intent == Intent.SWITCH_PREPAID:
            return self._offer(db, service, case, chat, parcel, Prepaid())
        if intent == Intent.CONFIRM:
            if kind:
                self._draft(chat, kind, data)
            return ask(data.get("waiting", "help"))
        if intent == Intent.RESCHEDULE or (kind == "reattempt" and intent == Intent.UNKNOWN):
            if kind != "reattempt":
                data = {}
            day = parsed.day or data.get("date")
            slot = parsed.slot or data.get("slot")
            problem = date_problem(day, now) if day else None
            if problem:
                self._draft(chat, "reattempt", {"slot": slot, "waiting": "date"})
                return reply(db, chat, say(lang, problem) + " — " + alternatives(now), now)
            if pending and not parsed.day and not parsed.slot:
                return ask("date")
            if not day or not slot or slot == "invalid":
                waiting = "date" if not day else "slot"
                self._draft(chat, "reattempt", {"date": day, "slot": slot, "waiting": waiting})
                return ask(waiting)
            request = Reattempt(date=day, slot=slot, note="Customer confirmed delivery")
            return self._offer(db, service, case, chat, parcel, request)
        address_context = kind == "address_update" or chat.ndr.reason_code == "ADDRESS_ISSUE"
        if (intent == Intent.ADDRESS_UPDATE or (address_context and intent == Intent.UNKNOWN)
                or (address_context and intent == Intent.CORRECTION and re.search(r"\d", text))):
            previous = data if kind == "address_update" else {}
            fields = merge_address(previous, text)
            pin = fields.get("pincode")
            error = None
            if pin and not re.fullmatch("[0-9]{6}", pin):
                fields.pop("pincode")
                error = "invalid_pin"
            waiting = missing(fields)
            if error or waiting in ("line1", "landmark", "pincode"):
                fields["waiting"] = "pincode" if error else waiting
                self._draft(chat, "address_update", fields)
                return ask(error or waiting)
            self._draft(chat, "address_update", fields)
            db.flush()
            return "address", (chat.version, parcel.awb, fields)
        if intent == Intent.UNKNOWN and chat.ndr.reason_code == "COD_NOT_READY":
            return ask("COD_NOT_READY")
        return ask("help")

    def _check_address(self, service, case, version, awb, fields):
        problem = None
        try:
            result = service.client.check_pincode(fields["pincode"])
            if not result.can_deliver:
                problem = "unserved" if result.valid else "invalid_pin"
                fields.pop("pincode")
                fields["waiting"] = "pincode"
            elif fields.get("require_city"):
                problem = fields["waiting"] = "city"
            elif not fields.get("city"):
                city = service.client.get_shipment(awb).address.city.get_secret_value().strip()
                if city:
                    fields["city"] = city
                    street, sep, tail = fields["line1"].rpartition(", ")
                    if sep and tail.casefold() == city.casefold():
                        fields["line1"] = street
                        if missing(fields):
                            problem = fields["waiting"] = "line1"
                else:
                    problem = fields["waiting"] = "city"
        except TMSError:
            problem = "failure"
        with self.sessions.begin() as db:
            _, chat, parcel = lock_chat(db, case.conversation_id)
            if (chat.version != version or chat.owner != "agent" or parcel.awb != awb
                    or suppressed(db, chat, parcel)):
                return silent()
            if not problem:
                try:
                    request = AddressUpdate(**fields)
                except ValidationError as exc:
                    field = exc.errors(include_input=False)[0]["loc"][0]
                    problem = fields["waiting"] = field
                    fields.pop(field, None)
                else:
                    return self._offer(db, service, case, chat, parcel, request)
            if problem == "failure":
                handoff(chat, self.clock())
            else:
                self._draft(chat, "address_update", fields)
            return reply(db, chat, say(chat.language, problem), self.clock())

    def finish(self, service, case, op_id):
        """One locked terminal message, including when a recovery worker wins the race."""
        with self.sessions.begin() as db:
            _, chat, parcel = lock_chat(db, case.conversation_id)
            if (chat.proposed_action != "run:" + op_id.hex or chat.owner != "agent"
                    or suppressed(db, chat, parcel)):
                return silent()
            op = service._operation(db, case, op_id)
            return self._complete(db, service, case, chat, parcel, op)

    def _complete(self, db, service, case, chat, parcel, op: Operation):
        now = self.clock()
        if op.status == "succeeded":
            request = service._snapshot(case, parcel.awb, op)
            resolve(chat, request.action, now)
            text = say(chat.language, "ok_" + request.action, when=when(chat.language, request))
        elif op.status in ("processing", "pending") and not op.review_required:
            text = say(chat.language, "pending")
        else:
            handoff(chat, now)
            text = say(chat.language, "failure")
        return reply(db, chat, text, now)
