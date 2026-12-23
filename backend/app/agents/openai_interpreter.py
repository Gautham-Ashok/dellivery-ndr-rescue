"""Optional interpretation only. Never generate customer prose or execute actions."""
import json
import logging
from datetime import timedelta
from time import perf_counter
from typing import Literal

import httpx2
from openai import OpenAI
from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, ValidationError, field_validator

from ..integrations.tms.writes import IST
from ..services.ai_budget import Budget
from ..services.privacy import APPROVED_LABELS, approved_cues
from .intents import Intent, Interpretation

# SDK debug logs can include headers, request bodies and error bodies.
for name in ("openai", "httpx2", "httpcore2"):
    logging.getLogger(name).propagate = False
    logging.getLogger(name).handlers = [logging.NullHandler()]


class Suggestion(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    intent: Literal["reschedule", "switch_prepaid", "human_request", "unknown"]
    language: Literal["en", "hi", "hinglish", "ta"]
    day_offset: StrictInt | None
    slot: Literal["morning", "afternoon", "evening"] | None
    clarification: StrictBool
    conflicting: StrictBool


INSTRUCTIONS = (
    "Identify the requested delivery service from ordered multilingual cues. Copy language exactly. "
    "Identify requests even before confirmation. Never authorize a change or infer payment success. "
    "Reason and pending are context only. METHOD_OR_SOURCE links a method or origin to a verb, "
    "which can come last. ONLY restricts the choice. Respect BEFORE, AFTER and negation. "
    "Reschedule means another visit or changed timing. Use day_offset 0 today through 3, "
    "and null for unspecified fields. For corrections give only changed details. "
    "A missing detail need not obscure a clear intent. For other intents both timing fields are null. "
    "Examples: AGAIN AFTER LUNCH suggests reschedule, afternoon, day null. "
    "Preferences such as NEED PAY ELECTRONIC suggest switch_prepaid. CASH alone is insufficient. "
    "NEED STAFF suggests human_request. If uncertain, negated or conflicting, request clarification "
    "and use unknown when no single service is supported."
)


class Context(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    reason: Literal["CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED", "COD_NOT_READY", "CUSTOMER_REFUSED"]
    language: Literal["en", "hi", "hinglish", "ta"]
    pending: Literal["none", "reattempt", "prepaid"]
    cues: tuple[str, ...]
    trigger: Literal["unknown", "correction"]

    @field_validator("cues")
    @classmethod
    def safe_labels(cls, cues):
        if not 1 <= len(cues) <= 18 or not set(cues) <= APPROVED_LABELS:
            raise ValueError("Unsupported glossary labels")
        return cues


def eligible(settings, chat, parsed, text):
    if (not settings.openai_enabled or not settings.openai_api_key
            or not settings.openai_api_key.get_secret_value().strip()
            or settings.openai_model != "gpt-4.1-mini"
            or parsed.intent not in (Intent.UNKNOWN, Intent.CORRECTION)
            or chat.proposed_action == "address_update" or chat.ndr.reason_code == "ADDRESS_ISSUE"):
        return None
    cues = approved_cues(text)
    if not set(cues).intersection({"ARRIVE", "AGAIN", "TIME", "NEXT", "EARLY", "LATE", "LUNCH",
                                   "PAY", "ELECTRONIC", "SUPPORT", "STAFF", "TALK", "UNSURE", "OTHER"}):
        return None
    try:
        return Context(reason=chat.ndr.reason_code, language=parsed.language,
                       pending=chat.proposed_action or "none", cues=cues, trigger=parsed.intent.value)
    except ValidationError:
        return None


def assess(result, context, now):
    """Record only the first reason for abstaining, never model text."""
    if result.conflicting:
        return None, "clarify_conflict"
    if result.clarification:
        return None, "clarify_requested"
    if result.intent == "unknown":
        return None, "clarify_unknown"
    if result.language != context.language:
        return None, "clarify_language"
    answer = interpret_suggestion(result, context, now)
    return answer, "accepted" if answer else "clarify_guard"


def interpret_suggestion(result, context, now):
    cues = set(context.cues)
    if cues & {"NEGATE", "OR", "UNSURE"}:
        return None
    intent = Intent(result.intent)
    day = None
    if intent == Intent.RESCHEDULE:
        if not cues & {"ARRIVE", "AGAIN", "TIME", "NEXT", "EARLY", "LATE", "LUNCH", "OTHER"}:
            return None
        if result.day_offset is not None:
            if not 0 <= result.day_offset <= 3 or not cues & {"DAY", "NEXT"}:
                return None
            day = (now.astimezone(IST).date() + timedelta(days=result.day_offset)).isoformat()
        if result.slot and not cues & {"EARLY", "LATE", "LUNCH"}:
            return None
        if context.pending == "reattempt" and not day and not result.slot:
            return None
    elif result.slot or result.day_offset is not None:
        return None
    elif intent == Intent.SWITCH_PREPAID and "ELECTRONIC" not in cues:
        return None
    elif intent == Intent.HUMAN_REQUEST and not cues & {"SUPPORT", "STAFF", "TALK"}:
        return None
    return Interpretation(intent, context.language, day, result.slot)


class Interpreter:
    def __init__(self, sessions, settings, transport=None, *, on_parsed=None):
        self.settings = settings
        self.budget = Budget(sessions, settings)
        self.transport = transport
        self.on_parsed = on_parsed

    def _request(self, payload):
        s = self.settings
        with httpx2.Client(timeout=s.openai_timeout_seconds, transport=self.transport,
                           follow_redirects=False, trust_env=False) as http:
            client = OpenAI(api_key=s.openai_api_key.get_secret_value(), http_client=http,
                            base_url="https://api.openai.com/v1", max_retries=0,
                            timeout=s.openai_timeout_seconds)
            return client.responses.parse(
                model=s.openai_model, instructions=INSTRUCTIONS, input=payload,
                text_format=Suggestion, max_output_tokens=s.openai_max_output_tokens,
                store=False, tools=[], tool_choice="none",
            )

    def suggest(self, context, now):
        if (not self.settings.openai_enabled or not self.settings.openai_api_key
                or self.settings.openai_model != "gpt-4.1-mini"):
            return None
        if not isinstance(context, Context):
            return None
        # Keep the parser's "unknown" classification local to accounting.
        payload = json.dumps(dict(context.model_dump(exclude={"trigger"}),
                                  correction=context.trigger == "correction"))
        if len((payload + INSTRUCTIONS + json.dumps(Suggestion.model_json_schema())).encode()) > 4096:
            return None
        try:
            key = self.budget.reserve(context.trigger)
        except Exception:
            return None  # Missing migration or unavailable database. Never spend without a reservation.
        if not key:
            return None
        start = perf_counter()
        counts, answer, status = None, None, "failed"
        try:
            response = self._request(payload)
            if response.usage:
                pair = (response.usage.input_tokens, response.usage.output_tokens)
                if all(type(n) is int and n >= 0 for n in pair):
                    counts = pair
            if response.status == "completed" and response.output_parsed is not None:
                result = Suggestion.model_validate(response.output_parsed)
                answer, status = assess(result, context, now)
                if self.on_parsed:
                    self.on_parsed(result.intent, result.language)
        except Exception:
            # Provider and parsing exceptions can embed sensitive information.
            pass
        try:
            self.budget.finish(key, status, int((perf_counter() - start) * 1000), counts)
        except Exception:
            return None
        return answer
