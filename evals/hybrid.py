"""Sequential frozen replay. Only the explicit --live CLI path connects to a provider."""
import argparse
import json
import subprocess
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from backend.app.agents import orchestrator
from backend.app.agents.openai_interpreter import Interpreter, eligible
from backend.app.core.config import ROOT, Settings
from backend.app.db.session import Database
from backend.app.services.ai_budget import Budget, INPUT_LIMIT
from backend.app.services.privacy import approved_cues

from .challenge import EXPECTED, REASONS, TURNS
from .dataset import Scenario
from .hybrid_metrics import Case, measure, compare, summarize, costs
from .hybrid_report import publish
from .replay import replay

LIMIT = Decimal("0.10")
MAX_REQUESTS = 60
HASHES = {
    "challenge_cases.py": "d4e0d6bc48837e1d48732e8656c3a805160b5addba641f6bab60eee86f266b0a",
    "challenge.py": "b306bf0b46c119fdb5b4d34277f6fe04d647a061d33eb3bfc90f52ac3507f03d",
}


def frozen():
    for name, expected in HASHES.items():
        content = Path(__file__).with_name(name).read_bytes().replace(b"\r\n", b"\n")
        if sha256(content).hexdigest() != expected:
            raise ValueError("Frozen source changed")
    scenarios = tuple(Scenario(reason, language, "Demo", "Example", turns)
                      for language, cases in TURNS.items()
                      for reason, turns in zip(REASONS, cases, strict=True))
    if len(scenarios) != 60 or len(EXPECTED) != len(REASONS):
        raise ValueError("Incomplete cohort")
    return scenarios


class RunBudget(Budget):
    """One instance per sequential run, shared across all isolated replays."""
    def __init__(self, sessions, settings):
        super().__init__(sessions, settings)
        self.held = {}
        self.tokens = Counter()
        self.stats = Counter()

    def reserve(self, reason):
        if len(self.held) >= MAX_REQUESTS or sum(self.held.values()) + self.ceiling > LIMIT:
            self.stats["run_denied"] += 1
            return None
        try:
            key = super().reserve(reason)
        except Exception:
            self.stats["ledger_errors"] += 1
            return None
        if key is None:
            self.stats["application_denied"] += 1
        else:
            self.held[key] = self.ceiling
        return key

    def finish(self, key, status, latency, counts):
        if counts is not None:
            self.tokens.update(inputs=counts[0], outputs=counts[1], reported=1)
        try:
            super().finish(key, status, latency, counts)
        except Exception:
            self.stats["ledger_errors"] += 1
            raise
        if counts is not None:
            self.held[key] = self.price(*counts)
        self.stats[status] += 1


class ObservedInterpreter(Interpreter):
    """Record categories around the real SDK call and application decision."""
    def __init__(self, sessions, settings, transport=None):
        super().__init__(sessions, settings, transport)
        self.budget = RunBudget(sessions, settings)
        self.intents = []
        self.fallback_steps = []

    def _request(self, payload):
        self.budget.stats["requests"] += 1
        try:
            return super()._request(payload)
        except Exception:
            self.budget.stats["request_errors"] += 1
            raise

    def suggest(self, context, now):
        answer = super().suggest(context, now)
        if answer:
            self.intents[-1] = answer.intent.value
        else:
            self.fallback_steps.append(len(self.intents))
        return answer


def evaluate_one(scenario, adapter=None):
    """No expectations are available here. The observer always returns the real gate result."""
    notes = Counter()
    intents = []
    if adapter:
        adapter.intents = intents
        adapter.fallback_steps = []
        before = adapter.budget.stats.copy()

    def configure(bot):
        bot.settings.openai_enabled = bool(adapter)
        if adapter:
            bot.settings.openai_api_key = adapter.settings.openai_api_key
            bot.settings.openai_model = adapter.settings.openai_model
            bot.interpreter = adapter

    def observe(settings, chat, parsed, text):
        context = eligible(settings, chat, parsed, text)
        intents.append(parsed.intent.value)
        if context:
            notes["eligible"] += 1
        elif parsed.intent.value not in ("unknown", "correction"):
            notes["recognized"] += 1
        elif chat.proposed_action == "address_update" or chat.ndr.reason_code == "ADDRESS_ISSUE":
            notes["address_local"] += 1
        elif not approved_cues(text):
            notes["privacy_blocked"] += 1
        else:
            notes["other_local"] += 1
        return context

    start = perf_counter()
    trace = None
    try:
        # Scoped observation in this standalone sequential process only.
        with patch.object(orchestrator, "eligible", observe):
            trace = replay(scenario, {"12"}, configure=configure)
    except Exception:
        notes["evaluation_errors"] += 1
    elapsed = (perf_counter() - start) * 1000
    notes["turns"] = len(scenario.turns)
    notes["outside_gate"] = len(scenario.turns) - len(intents)
    if adapter:
        notes.update(adapter.budget.stats - before)
        notes["fallback_turns"] = len(adapter.fallback_steps)
        if trace:
            notes["fallback_replies"] = sum(bool(trace.steps[n].replies) for n in adapter.fallback_steps)
    return trace, intents, notes, elapsed


def run(scenarios, adapter=None):
    rows = []
    for scenario, expected in zip(scenarios, EXPECTED * len(TURNS), strict=True):
        trace, intents, notes, elapsed = evaluate_one(scenario, adapter)
        row = Case(scenario.language, expected, notes, elapsed)
        try:
            if trace is not None:
                measure(row, scenario, trace, intents)
        except Exception:
            notes["evaluation_errors"] += 1
            row = Case(scenario.language, expected, notes, elapsed)
        rows.append(row)
    return rows


def configuration(s):
    return dict(model=s.openai_model, timeout_seconds=s.openai_timeout_seconds, input_reserve=INPUT_LIMIT,
                max_output_tokens=s.openai_max_output_tokens, max_requests=MAX_REQUESTS,
                run_usd=LIMIT, daily_usd=s.openai_max_daily_cost_usd, pilot_usd=s.openai_max_total_cost_usd,
                input_usd_per_million=s.openai_input_usd_per_million,
                output_usd_per_million=s.openai_output_usd_per_million, inr_per_usd=s.openai_inr_per_usd)


def coverage(stats, reported):
    if not reported:
        return "unverified"
    complete = (not stats["evaluation_errors"] and not stats["ledger_errors"]
                and stats["eligible"] == stats["requests"] == reported
                and not stats["failed"] and not stats["request_errors"])
    return "complete" if complete else "partial"


def live(scenarios, baseline, metadata):
    s = Settings(openai_enabled=True)
    if (not s.openai_api_key or not s.openai_api_key.get_secret_value().strip()
            or s.openai_model != "gpt-4.1-mini" or s.openai_timeout_seconds > 6
            or s.openai_input_usd_per_million < Decimal("0.40")
            or s.openai_output_usd_per_million < Decimal("1.60")):
        print("Live preflight failed. Check the key, model, timeout and configured prices.")
        return 1
    database = Database(s)
    try:
        adapter = ObservedInterpreter(database.session_factory(), s)
        hybrid = run(scenarios, adapter)
    finally:
        database.dispose()
    stats = summarize(hybrid)
    budget = adapter.budget
    total = stats["routing"]
    print("Live routing", json.dumps(total))
    status = coverage(total, budget.tokens["reported"])
    if status == "unverified":
        print("No reported provider usage. No live report written. Held USD", sum(budget.held.values()))
        return 1
    report = dict(metadata, status=status, configuration=configuration(s),
                  hybrid=stats, paired=compare(baseline, hybrid),
                  cost=costs(budget, len(hybrid), stats["rescues"], metadata["deterministic"]["rescues"]))
    publish(report)
    print("Hybrid", report["status"], stats["correct"], "/ 60. Estimated USD", report["cost"]["usd"])
    return 0 if status == "complete" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Allow paid requests after a deterministic replay")
    mode.add_argument("--save-baseline", action="store_true", help="Save a new offline snapshot once")
    args = parser.parse_args()
    scenarios = frozen()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                       stderr=subprocess.DEVNULL, text=True).strip()
    print("Frozen SHA256", HASHES["challenge_cases.py"])
    baseline = run(scenarios)
    stats = summarize(baseline)
    report = dict(revision=revision, sha256=HASHES, deterministic=stats)
    print("Deterministic", stats["correct"], "/ 60", stats["language"])
    if args.save_baseline:
        with (ROOT / "evals/results/challenge_deterministic.json").open("x", encoding="utf8") as file:
            json.dump(report, file, indent=2)
            file.write("\n")
    if stats["routing"]["evaluation_errors"]:
        print("Baseline incomplete. Paid execution blocked.")
        return 1
    if args.live:
        if any((ROOT / path).exists() for path in ("docs/evaluation_hybrid.md", "evals/results/hybrid.json")):
            print("Archive existing live reports before starting another run.")
            return 1
        return live(scenarios, baseline, report)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print("Evaluation stopped. Check frozen files, report destinations, configuration and ledger.")
        raise SystemExit(1)
