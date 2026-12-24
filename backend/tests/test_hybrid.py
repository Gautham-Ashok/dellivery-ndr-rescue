"""The only provider transport used here is an in-memory synthetic double."""
import json
from collections import Counter
from decimal import Decimal

import httpx2
import pytest
from sqlalchemy import select

from backend.app.core.config import Settings
from backend.app.services.ai_budget import ledger, usage
from backend.tests.test_openai import MockAI, AMBIGUOUS
from evals import hybrid
from evals.dataset import Scenario
from evals.fixtures import memory_db
from evals.hybrid_metrics import Case, compare, costs, economics, summarize
from evals.hybrid_report import markdown, publish


@pytest.fixture
def model():
    settings = Settings(_env_file=None, openai_enabled=True, openai_api_key="synthetic-test-only",
                        openai_model="gpt-4.1-mini", openai_input_usd_per_million="0.40",
                        openai_output_usd_per_million="1.60", openai_inr_per_usd=85,
                        openai_max_output_tokens=180, openai_max_daily_cost_usd="0.50",
                        openai_max_total_cost_usd="3")
    with memory_db() as sessions:
        ledger.create_all(sessions.kw["bind"])
        provider = MockAI()
        yield hybrid.ObservedInterpreter(sessions, settings, httpx2.MockTransport(provider)), provider


def scenario(*turns):
    return Scenario("CUSTOMER_NOT_REACHABLE","en","Demo","Example",turns)


def test_frozen_paired_replay_and_report(model, monkeypatch):
    adapter, provider = model
    cohort = hybrid.frozen()
    assert len(cohort) == 60 and sum(len(s.turns) for s in cohort) == 84
    seen = []
    original = hybrid.replay

    def record(s, *args, **kwargs):
        seen.append(s)
        return original(s, *args, **kwargs)

    monkeypatch.setattr(hybrid, "replay", record)
    baseline = hybrid.run(cohort)
    assert not provider.calls
    assisted = hybrid.run(cohort, adapter)
    assert seen[:60] == seen[60:] == list(cohort)
    a,b = summarize(baseline), summarize(assisted)
    assert a["correct"] == 60 and a["routing"]["requests"] == 0
    assert a["stop_violations"] == a["incorrect_modifications"] == a["duplicates"] == 0
    assert a["routing"]["evaluation_errors"] == b["routing"]["evaluation_errors"] == 0
    assert 0 < len(provider.calls) == b["routing"]["requests"] <= 60
    assert b["routing"]["privacy_blocked"] > 0
    assert a["scheduled_total"] == 12 and a["strict_total"] == 24
    report = dict(revision="test",sha256=hybrid.HASHES,status="complete",configuration=hybrid.configuration(adapter.settings),
                  deterministic=a,hybrid=b,paired=compare(baseline,assisted),
                  cost=costs(adapter.budget,60,b["rescues"],a["rescues"]))
    content = markdown(report)+json.dumps(report,default=str)
    assert "synthetic-test-only" not in content and "resp_test" not in content
    assert all(turn not in content for s in cohort for turn in s.turns if len(turn)>12)
    for call in provider.calls:
        assert set(json.loads(call["input"])) == {"reason","language","pending","cues","correction"}
        assert call["store"] is False and not call["tools"]


def test_integrity_rejects_changes(monkeypatch):
    monkeypatch.setitem(hybrid.HASHES, "challenge_cases.py", "tampered")
    with pytest.raises(ValueError):
        hybrid.frozen()


def test_paid_opt_in_must_be_exact(monkeypatch):
    monkeypatch.setattr("sys.argv", ["hybrid", "--li"])
    monkeypatch.setattr(hybrid, "live", lambda *_: pytest.fail("unexpected live run"))
    with pytest.raises(SystemExit) as error:
        hybrid.main()
    assert error.value.code == 2


def test_incomplete_runs_are_not_verified():
    stats = Counter(eligible=3, requests=3)
    assert hybrid.coverage(stats, 0) == "unverified"
    assert hybrid.coverage(stats, 2) == "partial"
    assert hybrid.coverage(stats, 3) == "complete"
    stats["failed"] = 1
    assert hybrid.coverage(stats, 3) == "partial"
    stats.update(eligible=1, run_denied=1)
    assert hybrid.coverage(stats, 3) == "partial"


@pytest.mark.parametrize("request_text,offline_writes", [(AMBIGUOUS, 1), ("Come next day early", 0)])
def test_provider_budget_and_fresh_database(model, request_text, offline_writes):
    adapter, provider = model
    case = scenario(request_text,"yes")
    before = hybrid.evaluate_one(case)[0]
    assisted, _, notes, _ = hybrid.evaluate_one(case,adapter)
    after = hybrid.evaluate_one(case)[0]
    assert before.steps == after.steps
    assert len(before.writes) == len(after.writes) == offline_writes
    assert assisted.outcome == "reattempt" and len(assisted.writes)==1
    assert notes["accepted"] == len(provider.calls) == 1
    with adapter.budget.sessions() as db:
        assert db.execute(select(usage.c.status)).scalar_one() == "accepted"
    summary = costs(adapter.budget,60,2,1)
    assert summary["usd"] == Decimal("0.000224")
    assert summary["inr"] == Decimal("0.01904")
    assert summary["usd_per_rescue"] == Decimal("0.000112")
    assert summary["incremental_usd_per_rescue"] == summary["usd"]
    assert costs(adapter.budget,60,0,0)["usd_per_rescue"] is None
    assert costs(adapter.budget,60,2,2)["incremental_usd_per_rescue"] is None


def test_request_limit(model):
    adapter, provider = model
    budget = adapter.budget
    for _ in range(60):
        key = budget.reserve("unknown")
        assert key
        budget.finish(key,"accepted",1,(400,40))
    _,_,notes,_ = hybrid.evaluate_one(scenario(AMBIGUOUS),adapter)
    assert notes["run_denied"] == 1 and not provider.calls


def test_cost_limit_before_call_and_unknown_usage(model):
    adapter, provider = model
    budget = adapter.budget
    for _ in range(int(hybrid.LIMIT // budget.ceiling)):
        key = budget.reserve("unknown")
        assert key
        budget.finish(key,"failed",1,None)
    assert sum(budget.held.values()) <= hybrid.LIMIT < sum(budget.held.values()) + budget.ceiling
    _,_,notes,_ = hybrid.evaluate_one(scenario(AMBIGUOUS),adapter)
    assert notes["run_denied"] == 1 and not provider.calls
    assert costs(budget,60,2,1)["usd_per_case"] is None


def test_application_budget(model):
    adapter, provider = model
    adapter.settings.openai_max_daily_cost_usd = Decimal(0)
    trace,_,notes,_ = hybrid.evaluate_one(scenario(AMBIGUOUS),adapter)
    assert not provider.calls and not trace.writes and notes["application_denied"] == 1
    assert notes["fallback_replies"] == 1


def test_privacy_gate(model):
    adapter, provider = model
    trace,_,notes,_ = hybrid.evaluate_one(scenario("Please help me example@invalid.test"),adapter)
    assert not provider.calls and notes["privacy_blocked"] == 1 and not trace.writes


def test_failure_fallback_and_no_unverified_report(model,caplog):
    adapter, provider = model
    provider.mode = "timeout"
    trace,_,notes,_ = hybrid.evaluate_one(scenario(AMBIGUOUS),adapter)
    assert not trace.writes and notes["failed"] == notes["request_errors"] == 1
    assert notes["fallback_replies"] == 1 and "SENSITIVE_ERROR" not in caplog.text
    assert sum(adapter.budget.held.values()) == adapter.budget.ceiling
    with pytest.raises(ValueError):
        publish({"hybrid":{"routing":{"requests":1}},"cost":{"input_tokens":0}})


def test_pairing_and_economics():
    def row(correct):
        return Case("hi","human",Counter(),1,correct)
    left = list(map(row,[True,True,False,False,False]))
    right = list(map(row,[True,False,True,True,False]))
    assert compare(left,right) == dict(both_correct=1,corrected=2,regressions=1,both_wrong=1,net_pp=20)
    with pytest.raises(ValueError):
        compare(left, right[:-1])
    assert economics(ai=0) is None
    assert economics(hosting=1,database=2,messaging=3,ai=4,human=5,rescues=3)["inr_per_rescue"] == 5
