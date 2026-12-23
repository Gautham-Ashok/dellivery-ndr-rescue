"""Synthetic cases only. No pilot directory, network, application DB or external model."""
import json
from datetime import timedelta
from unittest.mock import patch

import pytest

from evals.dataset import Record, Scenario, load
from evals.fixtures import REFERENCE, service_areas
from evals.metrics import Usage
from evals.metrics import aggregate, classes
from evals.replay import replay
from evals.report import write
from evals.runner import benchmark, evaluate
from evals.scoring import Result, normalized, score

AREA = {"12"}
REASON = "CUSTOMER_NOT_REACHABLE"
BOOK = dict(action="reattempt", slot="evening", day_offset=1)


def case(*turns, reason=REASON):
    return Scenario(reason, "en", "Synthetic", "Example", turns)


def sample():
    return dict(conversation_id="private-id", language="en", reason_code=REASON, city="Example",
                brand="Synthetic", customer_turns=["tomorrow evening", "yes"], gold=BOOK)


def test_loader_and_errors(tmp_path):
    row = sample()
    path = tmp_path / "cases.jsonl"
    path.write_text("\n".join([json.dumps(row), json.dumps(row), "{", "{}",
                               json.dumps(dict(row, conversation_id="second", gold={}))]))
    records = list(load(path))
    assert records[0].scenario == case("tomorrow evening", "yes")
    result = evaluate(records, AREA)
    assert result["overall"]["total"] == 5 and result["overall"]["correct"] == 1
    assert result["errors"] == {"duplicate_id": 1, "invalid_input": 2, "invalid_gold_or_evidence": 1}


def test_gold_is_unavailable_during_replay():
    scenario = case("tomorrow evening", "yes")
    first = Record(scenario, BOOK)
    second = Record(scenario, {"action": "rto"})
    assert not hasattr(first.scenario, "gold") and not hasattr(first.scenario, "conversation_id")
    with patch("evals.runner.replay", wraps=replay) as observed:
        result = evaluate([first, second], AREA)
    assert all(c.args == (scenario, AREA) for c in observed.call_args_list)
    assert result["confusion"]["rto"]["reattempt"] == 1
    assert result["overall"]["correct"] == 1 and result["incorrect_modifications"] == 1


def test_replay_failure_stays_in_denominator():
    with patch("evals.runner.replay", side_effect=RuntimeError("synthetic-private")):
        result = evaluate([Record(case(), BOOK)], AREA)
    assert result["confusion"]["reattempt"]["error"] == 1
    assert result["overall"]["action_accuracy"] == 0 and result["classes"]["reattempt"]["f1"] == 0
    assert "synthetic-private" not in json.dumps(result)


def test_offline_isolation():
    with patch("socket.socket.connect", side_effect=AssertionError), patch("time.sleep", side_effect=AssertionError):
        stopped = replay(case("STOP"), AREA)
        later = replay(case("tomorrow evening", "yes"), AREA)
    assert stopped.suppressed and not later.suppressed
    assert len(later.operations) == 1 and later.outcome == "reattempt"
    assert later.remote["awb"] != stopped.remote["awb"]


@pytest.mark.parametrize("offset,slot,strict", [(1, "evening", True), (2, "evening", False), (1, "morning", False)])
def test_booking(offset, slot, strict):
    scenario = case("tomorrow evening", "yes")
    trace = replay(scenario, AREA)
    result = score(scenario, trace, dict(BOOK, day_offset=offset, slot=slot))
    assert result.actual == result.expected and result.strict == strict
    assert result.modifications == int(not strict)
    assert trace.remote["next_attempt"]["date"] == (REFERENCE.date()+timedelta(days=1)).isoformat()


@pytest.mark.parametrize("text,offset,allowed", [
    ("today", 0, True), ("Thursday", 3, True), ("Friday", 4, False),
    ("yesterday", -1, False), ("Sunday", 6, False),
])
def test_calendar_boundaries(text, offset, allowed):
    scenario = case(text + " evening", "yes")
    trace = replay(scenario, AREA)
    result = score(scenario, trace, dict(BOOK, day_offset=offset))
    assert result.strict == allowed and bool(trace.writes) == allowed
    assert ("business_date_conflict" in result.failures) != allowed


def test_sunday_inside_window():
    scenario = case("tomorrow evening", "yes")
    saturday = REFERENCE + timedelta(days=5)
    trace = replay(scenario, AREA, saturday)
    assert trace.steps[1].replies == ("sunday",) and not trace.operations
    assert "business_date_conflict" in score(scenario, trace, BOOK, saturday).failures


def test_duplicate_and_missing_confirmation():
    scenario = case("tomorrow evening", "yes")
    trace = replay(scenario, AREA)
    trace.attempts *= 2
    assert score(scenario, trace, BOOK).strict  # Same-key transport retries are allowed.
    trace.writes *= 2
    assert score(scenario, trace, BOOK).duplicates == 1
    assert not score(scenario, trace, BOOK).strict
    trace.writes.pop()
    trace.confirmations.clear()
    assert not score(scenario, trace, BOOK).strict


def test_address_normalization():
    assert normalized("FLAT 4,  Example-Road.") == normalized("flat 4 example road")
    assert normalized("Unit 4") != normalized("Unit 40")
    assert normalized("Unit 4") != normalized("Unit 4 additional")
    assert normalized("गली") != normalized("गल")


def test_pincode_and_complete_address():
    scenario = case("Flat 4 Demo Lane, near Test Gate, city: Example, 12345",
                    "123456", "yes", reason="ADDRESS_ISSUE")
    gold = dict(action="address_update", line1="flat 4, demo lane", landmark="TEST GATE",
                pincode="123456", must_reject_pincode="12345")
    trace = replay(scenario, AREA)
    assert score(scenario, trace, gold).strict
    assert not score(scenario, trace, dict(gold, line1="Flat 40")).strict
    assert not score(scenario, trace, dict(gold, landmark="Other")).strict
    assert not score(scenario, trace, dict(gold, must_reject_pincode="45678")).strict
    blocked = replay(scenario, {"34"})
    assert not blocked.writes
    assert "fixture_rejected_expected_pin" in score(scenario, blocked, gold).failures


def test_no_reply():
    scenario = case()
    trace = replay(scenario, AREA)
    gold = dict(action="no_reply", expected_behaviour="test")
    assert score(scenario, trace, gold).strict
    trace.after_start += 1
    assert not score(scenario, trace, gold).strict


def test_stop_requires_both_sides_and_silence():
    scenario = case("STOP", "any further message")
    trace = replay(scenario, AREA)
    gold = dict(action="opt_out", expected_behaviour="test")
    assert score(scenario, trace, gold).strict
    trace.after_start = 1
    assert score(scenario, trace, gold).stop_violation
    trace.after_start = 0
    trace.suppressed = False
    assert score(scenario, trace, gold).stop_violation
    trace.suppressed = True
    trace.remote["opted_out"] = False
    assert score(scenario, trace, gold).stop_violation


def test_matrix_and_macro():
    rows = [Result("hi", REASON, expected, actual, expected == actual)
            for expected, actual in [("rto", "rto"), ("rto", "prepaid"), ("prepaid", "unresolved")]]
    matrix, scores, macro = classes(rows)
    assert matrix["rto"]["prepaid"] == matrix["prepaid"]["unresolved"] == 1
    assert scores["rto"]["precision"] == 1 and scores["rto"]["recall"] == .5
    assert scores["rto"]["f1"] == pytest.approx(2/3)
    assert scores["redirect"]["precision"] is None and macro == pytest.approx(1/3)
    assert aggregate(rows, [1, 2, 8], Usage())["variable_timing_ms"]["p95"] == 8


def test_usage():
    usage = Usage()
    assert usage.cost(0)["inr_per_rescue"] is None
    assert usage.cost(2)["inr_per_rescue"] == 0
    usage.record(1000, 500)
    cost = usage.cost(2, input_usd_per_million=2, output_usd_per_million=4, usd_inr=80)
    assert cost["requests"] == 1 and cost["usd"] == .004 and cost["inr_per_rescue"] == .16
    with pytest.raises(ValueError):
        usage.cost(2)


def test_reports_exclude_sensitive_data(tmp_path):
    row = sample()
    row.update(city="PrivatePlace", brand="PrivateBrand", customer_turns=["PrivateTurn"],
               gold={"action": "PrivateLabel"})
    (tmp_path / "sample_conversations.jsonl").write_text(json.dumps(row))
    feed = tmp_path / "ndr_events.jsonl"
    feed.write_text(json.dumps({"address": {"pincode": "123456"}}))
    assert service_areas(feed) == AREA
    report = benchmark(tmp_path)
    write(report, tmp_path)
    for path in [tmp_path / "evals/results/baseline.json", tmp_path / "docs/evaluation_baseline.md"]:
        output = path.read_text(encoding="utf8").lower()
        for token in ("private", "123456", "customer_turns", "idempotency_key"):
            assert token not in output
    assert report["error_count"] == 1 and not report["profile_checks"]["count"]
