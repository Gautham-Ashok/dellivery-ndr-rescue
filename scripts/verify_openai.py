"""Opt-in paid verification. Real accounting, synthetic chat and in-memory TMS."""
import argparse
from collections import Counter
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select

from backend.app.agents.openai_interpreter import Interpreter
from backend.app.agents.turns import lock_chat
from backend.app.core.config import Settings
from backend.app.db.session import Database
from backend.app.services.ai_budget import Budget, usage
from backend.app.services.operations import OperationService
from evals.dataset import Scenario
from evals.fixtures import Sandbox, memory_db

LIMIT = Decimal("0.02")
EXPECTED_INTENT = {"reattempt": "reschedule", "prepaid": "switch_prepaid", "human": "human_request"}
CLARIFICATIONS = ("clarify_requested", "clarify_unknown", "clarify_conflict",
                  "clarify_language", "clarify_guard")
CASES = (
    ("en", "Come next day before lunch", "reattempt"),
    ("hinglish", "Digital se pay please", "prepaid"),
    ("hi", "अगले दिन सवेरे आइए", "reattempt"),
    ("ta", "டிஜிட்டல் முறையில் செலுத்த", "prepaid"),
    ("en", "Could I speak to support staff", "human"),
)


class VerificationBudget(Budget):
    def __init__(self, sessions, settings):
        super().__init__(sessions, settings)
        self.keys = []

    def reserve(self, reason):
        if len(self.keys) >= 5 or (len(self.keys) + 1) * self.ceiling > LIMIT:
            return None
        key = super().reserve(reason)
        if key:
            self.keys.append(key)
        return key


def route_matches(local, bot, sandbox, identifier, lang, expected):
    if sandbox.attempts:
        return False
    with local() as db:
        case, chat, parcel = lock_chat(db, UUID(identifier))
        if chat.language != lang:
            return False
        if expected == "human":
            return chat.owner == "human" and chat.state == "handed_off"
        if (chat.owner != "agent" or chat.state != "awaiting_confirmation"
                or chat.proposed_action != expected or not chat.pending_confirmation_id):
            return False
        # Inspect the encrypted synthetic proposal without confirming or dispatching it.
        with sandbox.client(settings=bot.settings, api_key=sandbox.key) as client:
            service = OperationService(local, client, bot.settings, bot.clock)
            proposal = service.pending_request(case, parcel, chat)
        if expected == "reattempt":
            return proposal.date == sandbox.now.date() + timedelta(days=1) and proposal.slot == "morning"
        return proposal.mode == "prepaid"


def verify(settings, sessions, transport=None):
    # One synthetic turn at a time. Collect validated enums only, including abstentions.
    parsed = []
    adapter = Interpreter(sessions, settings, transport,
                          on_parsed=lambda intent, lang: parsed.append((intent, lang)))
    adapter.budget = budget = VerificationBudget(sessions, settings)
    results = []
    for lang, text, expected in CASES:
        reason = "COD_NOT_READY" if expected == "prepaid" else "CUSTOMER_NOT_REACHABLE"
        sandbox = Sandbox(Scenario(reason, lang, "Demo", "Example", ()), set())
        with memory_db() as local:
            bot = sandbox.bot(local)
            bot.settings.openai_enabled = True
            bot.settings.openai_api_key = settings.openai_api_key
            bot.interpreter = adapter
            identifier = bot.start_conversation(sandbox.awb, sandbox.key)["conversation_id"]
            before = len(budget.keys)
            parsed.clear()
            bot.handle_message(identifier, text)
            key = budget.keys[-1] if len(budget.keys) == before + 1 else None
            returned = parsed[0] if len(parsed) == 1 else ("unavailable", "unavailable")
            results.append((key, returned, route_matches(local, bot, sandbox, identifier, lang, expected)))
    with sessions() as db:
        rows = db.execute(select(usage).where(usage.c.id.in_(budget.keys))).all()
    statuses = {row.id: row.status for row in rows}
    reasons = Counter()
    matches = 0
    for number, ((lang, _, expected), (key, (intent, language), routed)) in enumerate(
            zip(CASES, results, strict=True), start=1):
        status = statuses.get(key)
        if status not in (*CLARIFICATIONS, "accepted", "failed", "reserved"):
            status = "unverified"
        reasons[status] += 1
        decision = "clarify" if status in CLARIFICATIONS else status
        reason = status if status in CLARIFICATIONS else "none"
        match = (routed and status == "accepted" and intent == EXPECTED_INTENT[expected]
                 and language == lang)
        matches += int(match)
        print(f"Scenario {number} expected_intent={EXPECTED_INTENT[expected]} returned_intent={intent} "
              f"expected_language={lang} returned_language={language} validation={decision} "
              f"clarification_reason={reason} route_match={match}")
    accepted = reasons["accepted"]
    passed = len(rows) == accepted == matches == len(CASES)
    print("Reserved requests", len(rows), "accepted interpretations", accepted,
          "verified routes", matches, "of", len(CASES))
    for reason in (*CLARIFICATIONS, "failed", "reserved", "unverified"):
        if reasons[reason]:
            print(reason, reasons[reason])
    print("Reported input tokens", sum(row.input_tokens or 0 for row in rows),
          "output tokens", sum(row.output_tokens or 0 for row in rows),
          "unknown usage", sum(row.input_tokens is None for row in rows))
    print("Estimated USD including unresolved reservations", sum(row.usd for row in rows))
    print("Verification", "PASS" if passed else "FAIL")
    return 0 if passed else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", required=True)
    parser.parse_args()
    settings = Settings(openai_enabled=True)
    if not settings.openai_api_key or settings.openai_model != "gpt-4.1-mini":
        print("Missing credentials or unsupported model.")
        return 1
    database = Database(settings)
    try:
        return verify(settings, database.session_factory())
    finally:
        database.dispose()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print("Verification unavailable. Check configuration and accounting migration.")
        raise SystemExit(1)
