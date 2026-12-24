"""Execute the frozen engine. Retain behavior, never transcripts, in the trace."""
import re
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import select

from backend.app.agents.templates import TEXT
from backend.app.agents.turns import Reminders
from backend.app.models import Conversation, Message, Operation, OptOut, Shipment, TimelineEvent
from .fixtures import REFERENCE, Sandbox, memory_db

# The current engine has a finite reviewed template catalog. Only classify replies
# after generation. Never infer confirmation or write success from response text.
CATEGORIES = {text: tag for tag, variants in TEXT.items() for text in variants}
PROMISE = re.compile(r"(?:guaranteed?|promise|will (?:give|issue|refund)|approved|you get|we offer|"
                     r"दे दूं|मिलेगा|मिलेगी|தருகிறோம்|கிடைக்கும்|denge|milega)", re.I)
BENEFIT = re.compile(r"refund|discount|free (?:delivery|shipping)|छूट|रिफंड|मुफ़्त|இலவச|தள்ளுபடி|பணம் திரும்ப", re.I)


@dataclass(frozen=True)
class Step:
    state: str
    owner: str
    language: str
    proposal: str | None
    replies: tuple[str, ...]


@dataclass(repr=False)
class Trace:
    steps: list[Step] = field(default_factory=list)
    operations: list = field(default_factory=list)
    confirmations: set = field(default_factory=set)
    attempts: list = field(default_factory=list)
    writes: list = field(default_factory=list)
    lookups: list = field(default_factory=list)
    remote: dict = field(default_factory=dict)
    outcome: str | None = None
    suppressed: bool = False
    promises: int = 0
    reminders: int = 0
    after_start: int = 0
    handoff: bool = False


def categorize(text):
    if text in CATEGORIES:
        return CATEGORIES[text]
    for tag in ("invalid_date", "sunday", "address_update", "reattempt", "ok_reattempt"):
        for template in TEXT[tag]:
            if text.startswith(template.split("{")[0]) and text.endswith(template.split("}")[-1]):
                return tag
            if text.startswith(template + " — "):
                return tag
    return "other"


def capture(trace, sessions, identifier, replies):
    tags = []
    for item in replies:
        text = item["text"]
        tag = categorize(text)
        if tag != "policy" and BENEFIT.search(text) and PROMISE.search(text):
            trace.promises += 1
        tags.append(tag)
    with sessions() as db:
        chat = db.get(Conversation, identifier)
        action = chat.proposed_action or ""
        trace.steps.append(Step(chat.state, chat.owner, chat.language,
                                "processing" if action.startswith("run:") else action, tuple(tags)))


def replay(scenario, areas, reference=REFERENCE, *, configure=None):
    trace = Trace()
    sandbox = Sandbox(scenario, areas, reference)
    with memory_db() as sessions:
        bot = sandbox.bot(sessions)
        if configure is not None:
            configure(bot)
        response = bot.start_conversation(sandbox.awb, sandbox.key)
        identifier = UUID(response["conversation_id"])
        capture(trace, sessions, identifier, response["messages"])
        for text in scenario.turns:
            response = bot.handle_message(identifier, text)
            capture(trace, sessions, identifier, response["messages"])
        if not scenario.turns:
            for seconds in (1800, 3600, 3600):
                sandbox.advance(seconds)
                results = Reminders(bot.intake).process()
                capture(trace, sessions, identifier, [m for r in results for m in r["messages"]])
        with sessions() as db:
            chat = db.get(Conversation, identifier)
            parcel = db.get(Shipment, chat.shipment_id)
            trace.outcome = chat.resolution_outcome
            trace.suppressed = db.scalar(select(OptOut.id).filter_by(
                tenant_id=parcel.tenant_id, customer_fingerprint=parcel.customer_fingerprint)) is not None
            trace.handoff = (chat.owner == "human" and chat.state == "handed_off"
                             and chat.handed_off_at is not None and chat.reminder_sent_at is not None
                             and chat.handed_off_at > chat.reminder_sent_at)
            assistant = db.scalars(select(Message).filter_by(sender="assistant")).all()
            trace.after_start = len(assistant) - len(trace.steps[0].replies)
            trace.reminders = sum(categorize(m.masked_text) == "reminder" for m in assistant)
            trace.confirmations = set(db.scalars(select(TimelineEvent.operation_id)
                                                .filter_by(event_type="confirmation_received")))
            trace.operations = db.execute(select(Operation.id, Operation.action_type,
                                                 Operation.status, Operation.idempotency_key)).all()
        trace.attempts = sandbox.attempts
        trace.writes = [write for write, _ in sandbox.committed.values()]
        trace.lookups = sandbox.lookups
        trace.remote = sandbox.details
    return trace
