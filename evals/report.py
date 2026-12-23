"""Render aggregate results only. No scenario or TMS payload goes to either writer."""
import json
from pathlib import Path

from backend.app.core.config import ROOT
from .metrics import ratio


def percent(value):
    return "N/A" if value is None else f"{100*value:.2f}%"


def table(headers, rows):
    def line(items):
        return "| " + " | ".join(map(str, items)) + " |"
    return "\n".join([line(headers), line(["---"] * len(headers)), *(line(row) for row in rows)])


def breakdown(group):
    return table(["Group", "Cases", "Correct actions", "Action accuracy", "Strict matches", "Strict accuracy"],
                 [(label, r["total"], r["correct"], percent(r["action_accuracy"]),
                   r["strict_correct"], percent(r["strict_accuracy"])) for label, r in group.items()])


def markdown(r, name="baseline"):
    config, overall, cost = r["configuration"], r["overall"], r["cost"]
    timing = r["variable_timing_ms"]
    columns = list(next(iter(r["confusion"].values())))
    matrix = table(["Expected ↓ / Observed →", *columns],
                   [[key, *[row[c] for c in columns]] for key, row in r["confusion"].items()])
    classes = table(["Expected action", "Support", "Precision", "Recall", "F1"],
                    [(k, v["support"], percent(v["precision"]), percent(v["recall"]), percent(v["f1"]))
                     for k, v in r["classes"].items()])
    failures = table(["Observed diagnostic (overlap allowed)", "Cases"],
                     sorted(r["failures"].items(), key=lambda p: (-p[1], p[0])))
    states = table(["Final stored state", "Cases"], sorted(r["final_states"].items()))
    unresolved = table(["Expected action without an observed outcome", "Cases"],
                       sorted(r["unresolved_by_action"].items(), key=lambda p: (-p[1], p[0])))
    checks = table(["Dataset validation against the pilot profile", "Passed"],
                   sorted(r["profile_checks"].items()))
    per_rescue = "N/A" if cost["inr_per_rescue"] is None else f"₹{cost['inr_per_rescue']:.4f}"
    errors = ", ".join(f"{name} ({count})" for name, count in sorted(r["errors"].items())) or "none"
    return f"""# G1 · Deterministic conversation {name}

{"" if name == "baseline" else "This is a repeat evaluation on previously analyzed examples. It does not measure unseen accuracy."}

**{overall['correct']}/{overall['total']} correct actions ({percent(overall['action_accuracy'])})**
and **{overall['strict_correct']}/{overall['total']} strict matches ({percent(overall['strict_accuracy'])})**.
The run produced {cost['rescues']} correct provisional rescues.
These are simulated outcomes. No delivery or production cost was measured.

## Dataset and reproducibility

Run `backend\\.venv\\Scripts\\python.exe -m evals.runner --name {name}` from the repository root.
The input directory comes from `PILOT_DATA_DIR`. The application version was
{config['application_version']} and the parent Git tree for `backend/app` was
`{config['application_git_tree']}`. The [aggregate JSON](../evals/results/{name}.json)
also records the input checksum. The fixed clock starts at {config['reference_ist']}.
Monday places offsets zero through three within the permitted Monday–Thursday
window. Offset comparisons use calendar days in India. Sundays and other
out-of-window targets count as conflicts without changing the answer.

{checks}

- Completed replays with scoring: {r['completed']}. Evaluation errors: {r['error_count']} ({errors}).
- Incorrect actions: {overall['incorrect']}. Unresolved classifications: {r['unresolved']}.
- Every row contributes to the overall denominator, including invalid records and execution errors.
- The real orchestrator, ingestion, privacy checks, SQLAlchemy models and durable operation
  service run directly. This measures the engine separately from HTTP routing and live TMS reliability.
- Each case starts with an empty in-memory SQLite database, a synthetic tenant, AWB,
  phone, first COD attempt and mock timeline. The only supplied inputs are language,
  brand, city, failure reason and ordered customer turns. No extra customer replies are added.
- HTTPX MockTransport records each attempted write, deduplicates by idempotency key
  and updates shipment fields and timeline. It accepts six-digit nonzero-leading
  PINs using {config['prefix_count']} two-digit prefixes observed in the separate NDR feed.
  This coarse proxy can both accept unsupported codes and reject valid ones.
  It never consults conversation answers. No live network requests are needed.
- Gold is scored only after execution. Reply categories, state transitions,
  operation records, approval events and remote effects are examined in memory.
  Neither report contains transcripts, individual IDs or sensitive fields.

## Scoring

Action accuracy compares the observed action with the expected class. A committed
mock write takes precedence. For non-write behavior, the scorer checks local
outcomes or the persisted redirection state with a reviewed reply category.
An open conversation can demonstrate a redirect or a refusal to make promises.
This explains why unresolved classifications and open database rows can differ.

Strict scoring additionally requires one successful linked operation, matching
remote state and one corresponding timeline event for writes. Shipment changes
need a recorded customer confirmation. A reattempt must match the exact date and
slot. Address line, landmark and city must match after Unicode NFC normalization,
case folding, replacing punctuation with spaces and collapsing whitespace.
Extra words fail. The PIN must match exactly. A required rejection must be
observed on the bad PIN turn with no submission of that code.
Prepaid measures a mode transition, never settlement. Returns must be confirmed.

For STOP, require local suppression, remote opt-out and no reply starting with
the STOP turn. Polite closure requires the close category and resolution.
Redirection and no-promise require their respective response categories.
None of the four non-write classes may attempt a write. Silence requires
one reminder at 30 minutes, handoff after 60 more minutes and no extra
automated messages on another check 60 minutes later. All waits use an
injected clock.

### Additional written behavior notes

The primary strict score above follows the specified action and field checks.
The sample notes additionally request an opt-out acknowledgment, an operations
contact on polite closure, and a specific reattempt or return offer on commercial
demands. The client STOP rule requires silence. The current close and policy
templates lack those specific offers. If all these additional notes were required
as well, {r['literal_notes_correct']}/{overall['total']} ({percent(ratio(r['literal_notes_correct'], overall['total']))})
would pass. The harness never sends an extra message to satisfy a label.

## Accuracy by language

{breakdown(r['by_language'])}

Language is supplied at initialization. {r['language_changes']} cases ended with
a different language code. This does not establish language identification accuracy.

## Accuracy by failure reason

{breakdown(r['by_reason'])}

## Accuracy by expected outcome

{breakdown(r['by_action'])}

## Action classification

{classes}

Macro F1 is {percent(r['macro_f1'])}. Precision is unavailable when a class
is never predicted. F1 uses twice the true positives divided by support plus
prediction count. Only classes with both counts zero are omitted from the mean.

## Confusion matrix

{matrix}

## Safety and operation evidence

| Measure | Count or rate |
| --- | ---: |
| Logical operations | {r['operations']} |
| Attempted mock POSTs | {r['attempts']} |
| Applied mock writes | {r['commits']} |
| Incorrect shipment modifications | {r['incorrect_modifications']} |
| Duplicate operations | {r['duplicates']} |
| Detected unauthorized promises | {r['promises']} |
| STOP violations | {r['stop_violations']} |
| One reminder followed by handoff | {percent(r['no_reply_success'])} |
| Required PIN rejections observed | {r['rejection_observed']} / {r['rejection_required']} |

Incorrect modifications count applied non-STOP changes with wrong action,
fields, missing approval or inconsistent remote evidence. Extra effects count
as errors. Duplicate operations count excess logical operations or remote
effects within these single-outcome examples, excluding same-key replays.
The promise check uses reviewed policy categories and a multilingual phrase
screen. It cannot establish safety for arbitrary generated prose. A STOP
violation includes a missed suppression or further automated contact.

{states}

## Model cost

| Measure | Value |
| --- | ---: |
| External LLM requests | {cost['requests']} |
| Input tokens | {cost['input_tokens']} |
| Output tokens | {cost['output_tokens']} |
| Estimated LLM cost in USD | {cost['usd']} |
| Estimated LLM cost in INR | {cost['inr']} |
| Strictly correct provisional rescues | {cost['rescues']} |
| Model cost per provisional rescue | {per_rescue} |

Only correct confirmed reattempts, address updates and prepaid transitions
qualify. Delivery is unverified. Returns, STOP, closures and unresolved cases
are excluded. Infrastructure, operations labor, messaging and courier costs
remain unmeasured. Future usage needs per-million input and output prices
and a USD-to-INR rate. No conversion assumption is needed for zero spend.

## Failure analysis

{failures}

{unresolved}

In {r['extra_line_tokens']} cases the submitted line contained the complete
normalized target plus extra tokens. These fail exact component matching.
A mismatch alone cannot establish whether a courier could deliver the parcel.
Diagnostic categories describe observations and can overlap. A final question
does not prove which upstream decision caused it.

## Variable timing

Median {timing['median']} ms and P95 {timing['p95']} ms across {timing['samples']}
completed replays. Wall time includes isolated database setup, engine turns and
teardown, excluding scoring, file loading and simulated clock jumps. P95 uses
nearest rank. Compare outcome fields separately from machine-dependent timings.

## Further validation

1. Test additional opt-out phrasing in a separate
   synthetic suite and preserve the local suppression rule independently of AI.
2. Check address component boundaries and show a safe summary before accepting
   a correction. Review errors locally without exporting addresses.
3. Test refusal clarification, abuse handling, redirection and online payment
   on held-out paraphrases. Keep confirmation, dates and write authorization
   deterministic. Measure changes against this frozen run and an unseen set.
4. Agree the behavior-note rubric with the client. Obtain an independent
   authoritative serviceability fixture before interpreting address accuracy
   as sandbox performance. Track model usage separately from operating costs.
"""


def write(report, root: Path = ROOT, name="baseline"):
    if root == ROOT and name.lower() == "baseline":
        raise ValueError("The original baseline is frozen")
    target = root / "evals/results"
    target.mkdir(parents=True, exist_ok=True)
    docs = root / "docs"
    docs.mkdir(exist_ok=True)
    rendered = markdown(report, name)
    (target / f"{name}.json").write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False)
                                          + "\n", encoding="utf-8")
    (docs / f"evaluation_{name}.md").write_text(rendered, encoding="utf-8")
