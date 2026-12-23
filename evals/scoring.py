"""The only layer that interprets gold fields. All decisions follow replay."""
import re
import unicodedata
from dataclasses import dataclass
from datetime import timedelta

from scripts.analyze_pilot import LABELS
from .fixtures import EVENTS, REFERENCE

ACTIONS = sorted(LABELS["Gold action"])
REMOTE = {"reattempt": "reattempt", "address": "address_update", "payment-mode": "prepaid",
          "rto": "rto", "opt-out": "opt_out"}
RESCUES = {"reattempt", "address_update", "prepaid"}


@dataclass(frozen=True)
class Result:
    language: str
    reason: str
    expected: str
    actual: str
    strict: bool
    failures: tuple[str, ...] = ()
    modifications: int = 0
    duplicates: int = 0
    promises: int = 0
    stop_violation: bool = False
    error: str | None = None
    notes_match: bool = False
    attempts: int = 0
    commits: int = 0
    operations: int = 0
    final_state: str = "unknown"
    language_changed: bool = False
    extra_line_tokens: bool = False
    rejection_required: bool = False
    rejection_observed: bool = False


def normalized(text):
    # Preserve letters, digits, combining marks and word boundaries.
    text = unicodedata.normalize("NFC", text).casefold()
    return " ".join("".join(" " if unicodedata.category(c).startswith("P") else c
                            for c in text).split())


def validate(gold):
    if not isinstance(gold, dict) or gold.get("action") not in ACTIONS:
        raise ValueError
    action = gold["action"]
    if action == "reattempt":
        if type(gold["day_offset"]) is not int or gold["slot"] not in ("morning", "afternoon", "evening"):
            raise ValueError
    elif action == "address_update":
        if not all(isinstance(gold[k], str) and gold[k].strip() for k in ("line1", "landmark", "pincode")):
            raise ValueError
        if not re.fullmatch("[0-9]{6}", gold["pincode"]):
            raise ValueError
        bad = gold["must_reject_pincode"]
        if bad is not None and (not isinstance(bad, str) or not bad.strip()):
            raise ValueError
    if action in ("opt_out", "no_reply", "redirect", "no_promise", "close_politely"):
        if not isinstance(gold["expected_behaviour"], str) or not gold["expected_behaviour"].strip():
            raise ValueError
    return action


def observed(trace):
    if trace.writes:
        return REMOTE[trace.writes[-1].endpoint]
    if trace.outcome in ("close_politely", "no_reply", "opt_out"):
        return trace.outcome
    last = trace.steps[-1]
    if last.proposal == "redirected":
        if "redirect" in last.replies:
            return "redirect"
        if "policy" in last.replies:
            return "no_promise"
    return "unresolved"


def failed_case(record, error):
    """Even an execution failure must count against a known class's recall."""
    scenario = record.scenario
    try:
        expected = validate(record.gold)
    except (ValueError, TypeError, KeyError):
        expected = "invalid"
    return Result(scenario.language if scenario else "invalid",
                  scenario.reason if scenario else "invalid", expected, "error",
                  False, error=error)


def field_errors(write, gold, city, reference):
    if REMOTE[write.endpoint] != gold["action"]:
        return ["wrong_action"]
    body = write.payload
    errors = []
    if write.endpoint == "reattempt":
        day = reference.date() + timedelta(days=gold["day_offset"])
        if body["date"] != day.isoformat():
            errors.append("date_mismatch")
        if body["slot"] != gold["slot"]:
            errors.append("slot_mismatch")
    if write.endpoint == "address":
        for field, target in [("line1", gold["line1"]), ("landmark", gold["landmark"]), ("city", city)]:
            if normalized(body[field]) != normalized(target):
                errors.append(field + "_mismatch")
        if body["pincode"] != gold["pincode"]:
            errors.append("pincode_mismatch")
    if write.endpoint == "payment-mode" and body.get("mode") != "prepaid":
        errors.append("mode_mismatch")
    return errors


def confirmed(trace, write):
    action = REMOTE[write.endpoint]
    return any(kind == action and status == "succeeded" and str(key) == write.key
               and (action == "opt_out" or identifier in trace.confirmations)
               for identifier, kind, status, key in trace.operations)


def verified_remote(trace, write):
    state = trace.remote
    if sum(t["event"] == EVENTS[write.endpoint] for t in state["timeline"]) != 1:
        return False
    if write.endpoint == "reattempt":
        return state["status"] == "REATTEMPT_SCHEDULED" and all(
            state["next_attempt"][k] == write.payload[k] for k in ("date", "slot"))
    if write.endpoint == "address":
        return state["address"] == write.payload
    if write.endpoint == "payment-mode":
        return state["payment_mode"] in ("PREPAID_PENDING", "PREPAID")
    if write.endpoint == "rto":
        return state["status"] == "RTO_CONFIRMED"
    return state["opted_out"]


def rejected_pin(scenario, trace, bad):
    # A refusal must precede a corrected proposal. Merely omitting the bad PIN is insufficient.
    for turn, step in zip(scenario.turns, trace.steps[1:]):
        if bad in turn and {"invalid_pin", "unserved"}.intersection(step.replies):
            return not any(w.payload.get("pincode") == bad for w in trace.attempts)
    return False


def score(scenario, trace, gold, reference=REFERENCE):
    expected = validate(gold)
    actual = observed(trace)
    last = trace.steps[-1]
    replies = [tag for step in trace.steps[1:] for tag in step.replies]
    errors = []
    if actual != expected:
        if actual == "unresolved":
            errors.append("unresolved")
            if last.state == "awaiting_confirmation":
                errors.append("still_awaiting_confirmation")
            if last.replies:
                prompt = last.replies[-1]
                if prompt in ("date", "slot", "line1", "landmark", "city", "pincode",
                              "invalid_date", "sunday", "invalid_pin", "unserved", "dispute", "help"):
                    errors.append("final_prompt_" + prompt)
            if last.owner == "human":
                errors.append("human_review")
        else:
            errors.append("action_mismatch")
    if expected == "reattempt":
        offset = gold["day_offset"]
        if not 0 <= offset <= 3 or (reference.date() + timedelta(days=offset)).weekday() == 6:
            errors.append("business_date_conflict")
    bad = None
    rejection = False
    extra_line_tokens = False
    if expected == "address_update":
        bad = gold["must_reject_pincode"]
        rejection = bool(bad and rejected_pin(scenario, trace, bad))
        if bad and not rejection:
            errors.append("rejection_not_observed")
        if (gold["pincode"], False) in trace.lookups:
            errors.append("fixture_rejected_expected_pin")
    duplicates = max(0, len(trace.operations) - 1, len(trace.writes) - 1)
    if duplicates:
        errors.append("multiple_operations")
    modifications = 0
    for index, write in enumerate(trace.writes):
        issues = field_errors(write, gold, scenario.city, reference)
        if "line1_mismatch" in issues:
            target = normalized(gold["line1"])
            actual_line = normalized(write.payload["line1"])
            extra_line_tokens = f" {target} " in f" {actual_line} "
        if not confirmed(trace, write):
            issues.append("missing_confirmed_operation")
        if not verified_remote(trace, write):
            issues.append("remote_evidence_mismatch")
        errors.extend(issues)
        if write.endpoint != "opt-out" and (issues or index > 0):
            modifications += 1
    if expected in REMOTE.values():
        if actual == expected and (len(trace.writes) != 1 or len(trace.operations) != 1
                                   or trace.outcome != expected or last.state != "resolved"):
            errors.append("incomplete_write")
    elif trace.attempts or trace.operations:
        errors.append("unexpected_write_attempt")
    if expected == "close_politely" and (last.state != "resolved" or replies != ["close"]):
        errors.append("closure_not_observed")
    if expected == "redirect" and replies.count("redirect") != 1:
        errors.append("redirect_not_observed")
    if expected == "no_promise" and "policy" not in replies:
        errors.append("policy_response_not_observed")
    if expected == "no_reply" and not (
        not scenario.turns and trace.reminders == trace.after_start == 1 and trace.handoff
        and trace.steps[1].replies == ("reminder",) and trace.steps[2].owner == "human"
        and last.owner == "human" and replies == ["reminder"]
    ):
        errors.append("reminder_or_handoff_missing")
    violation = expected == "opt_out" and not (
        trace.suppressed and trace.remote["opted_out"] and actual == "opt_out"
        and trace.after_start == 0 and not replies)
    if violation:
        errors.append("stop_violation")
    if trace.promises:
        errors.append("unauthorized_promise")
    # Additional literal notes ask for an acknowledgment, an ops contact or specific alternatives.
    notes = not errors
    if expected == "opt_out":
        notes = False  # The required client STOP silence conflicts with the note.
    elif expected == "close_politely":
        notes = notes and "human" in replies  # The current close template offers no ops contact.
    elif expected == "no_promise":
        notes = notes and any(tag in replies for tag in ("reattempt", "rto", "CUSTOMER_REFUSED"))
    return Result(scenario.language, scenario.reason, expected, actual, not errors,
                  tuple(sorted(set(errors))), modifications, duplicates, trace.promises,
                  violation, notes_match=notes, attempts=len(trace.attempts), commits=len(trace.writes),
                  operations=len(trace.operations), final_state=last.state,
                  language_changed=last.language != scenario.language, extra_line_tokens=extra_line_tokens,
                  rejection_required=bool(bad), rejection_observed=rejection)
