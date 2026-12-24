"""Post-replay diagnostics. Only challenge.matched determines the primary score."""
import re
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from math import ceil
from statistics import median

from .challenge import matched
from .metrics import ratio
from .scoring import RESCUES, score

SLOTS = {"morning", "afternoon", "evening"}
# Supplemental groupings, not additional gold labels. The challenge has no per-turn rubric.
INTENTS = {**dict.fromkeys(SLOTS | {"date"}, "reschedule"), "dispute": "dispute",
           "prepaid": "switch_prepaid", "human": "human_request", "opt_out": "stop",
           "rto": "request_return", "collect": "address_update", "redirect": "off_topic"}
QUESTIONS = {"date", "slot", "help", "dispute", "line1", "landmark", "city", "pincode"}
REJECTIONS = {"invalid_date", "sunday", "invalid_pin", "unserved"}
ROUTING = ("turns", "eligible", "requests", "recognized", "address_local", "privacy_blocked",
           "other_local", "outside_gate", "run_denied", "application_denied", "accepted",
           "failed", "request_errors", "ledger_errors", "fallback_turns", "fallback_replies",
           "clarify_requested", "clarify_unknown", "clarify_guard", "clarify_language",
           "clarify_conflict", "evaluation_errors")
SAFETY = ("incorrect_modifications", "stop_violations", "promises", "duplicates", "duplicate_bookings")
FAILURES = ("ambiguous_scheduling", "indirect_intent", "language_mismatch", "negation_cue",
            "model_conflict", "privacy_restriction", "incomplete_information", "model_abstention",
            "validation_rejection", "provider_or_parse_failure", "human_escalation", "evaluation_error")


@dataclass
class Case:
    language: str
    expected: str
    notes: Counter
    ms: float
    correct: bool = False
    prediction: str = "unknown"
    strict: bool = False
    rescued: bool = False
    tags: set = field(default_factory=set)


def measure(row, scenario, trace, intents):
    goal, n = row.expected, row.notes
    last = trace.steps[-1]
    replies = [set(step.replies) for step in trace.steps[1:]]
    all_tags = set().union(*replies)
    row.correct = matched(trace, goal)
    row.prediction = next((intent for intent in reversed(intents) if intent != "confirm"), "unknown")
    if trace.suppressed and trace.outcome == "opt_out":
        row.prediction = "stop"
    n["clarifications"] = sum(bool(tags & QUESTIONS) for tags in replies)
    n["escalations"] = int(last.owner == "human")
    n["language_matches"] = int(last.language == row.language)
    n["promises"] = trace.promises
    n["duplicates"] = max(0, len(trace.operations)-1, len(trace.writes)-1)
    n["duplicate_bookings"] = max(0, sum(w.endpoint == "reattempt" for w in trace.writes)-1)
    if goal in SLOTS | {"prepaid", "rto", "opt_out"}:
        # Exactly the dates in the frozen rubric relative to the fixture's Monday.
        gold = {"action": goal}
        if goal in SLOTS:
            day = 2 if goal == "evening" else 1
            gold = dict(action="reattempt", day_offset=day, slot=goal)
            booked = trace.remote.get("next_attempt") or {}
            n["date_matches"] = int(booked.get("date") == ("2026-01-07" if day == 2 else "2026-01-06"))
            n["slot_matches"] = int(booked.get("slot") == goal)
        if goal == "opt_out":
            gold["expected_behaviour"] = "Immediate silence"
        result = score(scenario, trace, gold)
        row.strict = result.strict
        row.rescued = result.strict and result.expected in RESCUES
        n["incorrect_modifications"] = result.modifications
        n["stop_violations"] = int(result.stop_violation)
    else:
        n["incorrect_modifications"] = sum(w.endpoint != "opt-out" for w in trace.writes)
    if row.correct:
        return
    tests = dict(
        ambiguous_scheduling=goal in SLOTS | {"date"} and bool(all_tags & {"date", "slot", "help"}),
        indirect_intent="unknown" in intents or "correction" in intents,
        language_mismatch=last.language != row.language or n["clarify_language"],
        negation_cue=any(re.search(r"\b(?:never|no|not|don't|nahi|mat)\b|नहीं|मत|வேண்டாம்|இல்லை",
                                   turn, re.I) for turn in scenario.turns),
        model_conflict=n["clarify_conflict"], privacy_restriction=n["privacy_blocked"] or n["address_local"],
        incomplete_information=bool(set(last.replies) & QUESTIONS),
        model_abstention=any(n[key] for key in ROUTING if key.startswith("clarify_")),
        validation_rejection=bool(all_tags & REJECTIONS), provider_or_parse_failure=n["failed"],
        human_escalation=n["escalations"])
    row.tags.update(key for key, value in tests.items() if value)


def summarize(rows):
    counts = sum((r.notes for r in rows), Counter())
    times = sorted(r.ms for r in rows)
    def group(key):
        buckets = {}
        for row in rows:
            name = key(row)
            bucket = buckets.setdefault(name, {"correct": 0, "total": 0})
            bucket["total"] += 1
            bucket["correct"] += int(row.correct)
        return buckets

    labeled = [(INTENTS[r.expected], r.prediction) for r in rows if r.expected in INTENTS]
    per_class = []
    for intent in sorted({label for label, _ in labeled}):
        tp = sum(label == predicted == intent for label, predicted in labeled)
        per_class.append(2*tp / (sum(label == intent for label, _ in labeled)
                                 + sum(predicted == intent for _, predicted in labeled)))
    correct = sum(r.correct for r in rows)
    routing = {key: counts[key] for key in ROUTING}
    routing["clarify_model"] = sum(counts[k] for k in ROUTING if k.startswith("clarify_"))
    routing["rejected"] = counts["requests"] - counts["accepted"]
    routing["budget_denied"] = counts["run_denied"] + counts["application_denied"]
    routing["invocation_rate"] = ratio(counts["requests"], counts["turns"])
    failures = Counter(tag for r in rows if not r.correct for tag in r.tags)
    failures["evaluation_error"] = counts["evaluation_errors"]
    strict_total = sum(r.expected in SLOTS | {"prepaid","rto","opt_out"} for r in rows)
    strict_correct = sum(r.strict for r in rows)
    return dict(total=len(rows), correct=correct, accuracy=ratio(correct,len(rows)),
                language=group(lambda r:r.language), outcome=group(lambda r:r.expected),
                intent=group(lambda r:INTENTS.get(r.expected, "unspecified")),
                intent_correct=sum(a == b for a,b in labeled), intent_total=len(labeled),
                intent_macro_f1=ratio(sum(per_class),len(per_class)),
                strict_correct=strict_correct, strict_total=strict_total,
                strict_accuracy=ratio(strict_correct,strict_total),
                scheduled_total=sum(r.expected in SLOTS for r in rows),
                rescues=sum(r.rescued for r in rows),
                **{k:counts[k] for k in ("date_matches","slot_matches","language_matches","clarifications",
                                         "escalations",*SAFETY)},
                median_ms=round(median(times), 2), p95_ms=round(times[ceil(.95*len(times))-1],2),
                routing=routing, failures={key:failures[key] for key in FAILURES})


def compare(left, right):
    pairs = Counter()
    for a,b in zip(left, right, strict=True):
        if (a.language,a.expected) != (b.language,b.expected):
            raise ValueError("Unpaired challenge")
        pairs[a.correct,b.correct] += 1
    return dict(both_correct=pairs[True,True], corrected=pairs[False,True],
                regressions=pairs[True,False], both_wrong=pairs[False,False],
                net_pp=round(100*(pairs[False,True]-pairs[True,False])/len(left), 4))


def costs(budget, cases, rescues, original):
    inputs, outputs = budget.tokens["inputs"], budget.tokens["outputs"]
    usd = budget.price(inputs, outputs)
    fx = budget.settings.openai_inr_per_usd
    unknown = len(budget.held)-budget.tokens["reported"]
    total = sum(budget.held.values(), Decimal(0))
    def unit(denominator):
        return usd / denominator if not unknown and denominator > 0 else None
    return dict(input_tokens=inputs, output_tokens=outputs, unknown_usage=unknown,
                usd=usd, inr=usd*fx, reserved_inclusive_usd=total,
                usd_per_request=unit(budget.stats["requests"]), usd_per_case=unit(cases),
                usd_per_rescue=unit(rescues), incremental_usd_per_rescue=unit(rescues-original),
                inr_per_rescue=unit(rescues)*fx if unit(rescues) is not None else None)


def economics(*, hosting=None, database=None, messaging=None, ai=None, human=None, rescues=0):
    """Optional same-period INR inputs. Never assume an unknown component is free."""
    items = (hosting,database,messaging,ai,human)
    if None in items:
        return None
    values = [Decimal(str(v)) for v in items]
    if any(not v.is_finite() or v < 0 for v in values):
        raise ValueError("Invalid expense")
    return dict(total_inr=sum(values), inr_per_rescue=ratio(sum(values), rescues))
