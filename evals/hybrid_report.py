"""Render only aggregate evaluation data. Offline commands never call publish."""
import json

from backend.app.core.config import ROOT
from .fixtures import REFERENCE


def number(value):
    return "Unavailable" if value is None else f"{value:.10f}".rstrip("0").rstrip(".")


def fraction(correct, total):
    return f"{correct}/{total} ({correct/total:.2%})" if total else "Unavailable"


def markdown(report):
    a, b = report["deterministic"], report["hybrid"]
    paired = report["paired"]
    lines = ["# RescueDesk synthetic hybrid evaluation", "",
             f"**Run status — {report['status']}**", ""]
    if report["status"] != "complete":
        lines += ["Incomplete provider coverage or evaluation errors. Scores include fallbacks. "
                  "Do not treat this as a fully verified comparison.", ""]
    lines += [
        "Both passes use the same frozen developer challenge, real orchestrator, confirmation rules, "
        "operation service and stateful mock TMS. Each replay uses fresh in-memory storage. "
        "Only the live AI ledger persists. The model receives approved cues and context only.",
        "", f"Git HEAD `{report['revision']}`. Fixed reference {REFERENCE.isoformat()}.",
        *[f"- {name} SHA-256 (LF) `{digest}`" for name,digest in report["sha256"].items()],
        "", "## Configuration", "",
        *[f"- {key.replace('_',' ')} = {value}" for key,value in report["configuration"].items()],
        "", "## Results", "",
        "| Measure | Deterministic | Hybrid |", "|---|---:|---:|"]
    for key, denominator in (("correct","total"),("strict_correct","strict_total"),
                             ("intent_correct","intent_total"),("language_matches","total"),
                             ("date_matches","scheduled_total"),("slot_matches","scheduled_total")):
        lines.append(f"| {key.replace('_',' ')} | {fraction(a[key],a[denominator])} | "
                     f"{fraction(b[key],b[denominator])} |")
    for key in ("intent_macro_f1", "rescues", "clarifications", "escalations", "incorrect_modifications",
                "stop_violations", "promises", "duplicates", "duplicate_bookings", "median_ms", "p95_ms"):
        lines.append(f"| {key.replace('_',' ')} | {number(a[key])} | {number(b[key])} |")
    lines += ["", f"Net route change {paired['net_pp']:+.2f} percentage points. "
              f"Both correct {paired['both_correct']}, newly correct {paired['corrected']}, "
              f"regressions {paired['regressions']}, both incorrect {paired['both_wrong']}.",
              "", "Primary correctness uses the unchanged challenge matcher. Supplemental strict "
              "scoring uses the existing operation scorer only for explicit write targets. "
              "Correct rescues require strict corrective outcomes. Scheduled dates and slots use "
              "committed booking fields over all expected bookings, including misses. "
              "Clarifications count turns with detail, help or dispute prompts. Escalations count "
              "final human owners. Latency includes fixture setup and replay, with nearest-rank p95.",
              "", "There is no independent per-turn intent annotation. Intent accuracy and macro F1 "
              "use a proxy comparing outcome-derived categories to the last non-confirmation parse "
              "or accepted suggestion, with suppressed STOP recognized locally. Unspecified cases "
              "are excluded only from these supplemental intent measures. Language matches compare "
              "the final conversation language with the input language."]
    for key in ("language","outcome","intent"):
        lines += ["", "## Route accuracy by " + key, "", "| Group | Deterministic | Hybrid |","|---|---:|---:|"]
        for name, group in a[key].items():
            lines.append(f"| {name} | {fraction(**group)} | {fraction(**b[key][name])} |")
    for key in ("routing","failures"):
        lines += ["", "## " + key.title(), "", "| Indicator | Deterministic | Hybrid |","|---|---:|---:|"]
        for name, value in a[key].items():
            lines.append(f"| {name.replace('_',' ')} | {number(value)} | {number(b[key][name])} |")
    lines += ["", "Requests are attempted SDK calls. Invocation rate divides requests by customer turns. "
              "Recognized turns already had a deterministic intent. Privacy blocks count unknown or "
              "correction turns lacking approved cues, including vocabulary gaps. Address cases stay local. "
              "Outside-gate turns include STOP. Fallback replies count observable local replies after "
              "no model suggestion, regardless of correctness. Provider and parsing failures can overlap.",
              "", "Failure tags overlap and describe observations only. Scheduling prompts, unknown "
              "parses, negation markers and language changes do not prove root causes. "
              f"{b['failures']['privacy_restriction']} missed routes had a local privacy or address "
              "restriction. There is no counterfactual evidence that sending more text would help.",
              "", "## Estimated model costs", "",
              *[f"- {key.replace('_',' ')} = {number(value)}" for key,value in report["cost"].items()],
              "", "USD and INR use reported tokens. Unknown usage retains the full reservation and "
              "disables unit costs. Incremental cost requires a positive net gain in correct rescues. "
              "These estimates exclude hosting, database, messaging and human labor. They are neither "
              "provider invoices nor verified delivery savings.",
              "", "## Limitations and recommendations", "",
              "This is a previously examined synthetic set, separate from the official 300 development "
              "cases and unseen external validation. A provisional rescue does not establish delivery. "
              "Review regressions and safety flags before enabling AI. Validate on a new frozen cohort "
              "with independent intent annotations before generalizing. Keep privacy controls intact."]
    return "\n".join(lines)+"\n"


def publish(report):
    if not report["hybrid"]["routing"]["requests"] or not report["cost"]["input_tokens"]:
        raise ValueError("No measured model use")
    rendered = markdown(report)
    payload = json.dumps(report, indent=2, default=str)+"\n"
    for path, content in (("evals/results/hybrid.json",payload), ("docs/evaluation_hybrid.md",rendered)):
        with (ROOT/path).open("x", encoding="utf8") as file:
            file.write(content)
