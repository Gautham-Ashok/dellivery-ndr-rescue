# G1 · Deterministic conversation deterministic_10c

This is a repeat evaluation on previously analyzed examples. It does not measure unseen accuracy.

**300/300 correct actions (100.00%)**
and **300/300 strict matches (100.00%)**.
The run produced 183 correct provisional rescues.
These are simulated outcomes. No delivery or production cost was measured.

## Dataset and reproducibility

Run `backend\.venv\Scripts\python.exe -m evals.runner --name deterministic_10c` from the repository root.
The input directory comes from `PILOT_DATA_DIR`. The application version was
0.1.0 and the parent Git tree for `backend/app` was
`1e1d03f80eb30568525c2779ff550bd3b072af6d`. The [aggregate JSON](../evals/results/deterministic_10c.json)
also records the input checksum. The fixed clock starts at 2026-01-05T10:00:00+05:30.
Monday places offsets zero through three within the permitted Monday–Thursday
window. Offset comparisons use calendar days in India. Sundays and other
out-of-window targets count as conflicts without changing the answer.

| Dataset validation against the pilot profile | Passed |
| --- | --- |
| by_action | True |
| by_language | True |
| by_reason | True |
| count | True |
| valid_unique_records | True |

- Completed replays with scoring: 300. Evaluation errors: 0 (none).
- Incorrect actions: 0. Unresolved classifications: 0.
- Every row contributes to the overall denominator, including invalid records and execution errors.
- The real orchestrator, ingestion, privacy checks, SQLAlchemy models and durable operation
  service run directly. This measures the engine separately from HTTP routing and live TMS reliability.
- Each case starts with an empty in-memory SQLite database, a synthetic tenant, AWB,
  phone, first COD attempt and mock timeline. The only supplied inputs are language,
  brand, city, failure reason and ordered customer turns. No extra customer replies are added.
- HTTPX MockTransport records each attempted write, deduplicates by idempotency key
  and updates shipment fields and timeline. It accepts six-digit nonzero-leading
  PINs using 10 two-digit prefixes observed in the separate NDR feed.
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
as well, 248/300 (82.67%)
would pass. The harness never sends an extra message to satisfy a label.

## Accuracy by language

| Group | Cases | Correct actions | Action accuracy | Strict matches | Strict accuracy |
| --- | --- | --- | --- | --- | --- |
| en | 94 | 94 | 100.00% | 94 | 100.00% |
| hi | 69 | 69 | 100.00% | 69 | 100.00% |
| hinglish | 88 | 88 | 100.00% | 88 | 100.00% |
| ta | 49 | 49 | 100.00% | 49 | 100.00% |

Language is supplied at initialization. 0 cases ended with
a different language code. This does not establish language identification accuracy.

## Accuracy by failure reason

| Group | Cases | Correct actions | Action accuracy | Strict matches | Strict accuracy |
| --- | --- | --- | --- | --- | --- |
| ADDRESS_ISSUE | 70 | 70 | 100.00% | 70 | 100.00% |
| COD_NOT_READY | 37 | 37 | 100.00% | 37 | 100.00% |
| CUSTOMER_NOT_REACHABLE | 101 | 101 | 100.00% | 101 | 100.00% |
| CUSTOMER_REFUSED | 45 | 45 | 100.00% | 45 | 100.00% |
| FUTURE_DELIVERY_REQUESTED | 47 | 47 | 100.00% | 47 | 100.00% |

## Accuracy by expected outcome

| Group | Cases | Correct actions | Action accuracy | Strict matches | Strict accuracy |
| --- | --- | --- | --- | --- | --- |
| address_update | 55 | 55 | 100.00% | 55 | 100.00% |
| close_politely | 20 | 20 | 100.00% | 20 | 100.00% |
| no_promise | 17 | 17 | 100.00% | 17 | 100.00% |
| no_reply | 21 | 21 | 100.00% | 21 | 100.00% |
| opt_out | 15 | 15 | 100.00% | 15 | 100.00% |
| prepaid | 31 | 31 | 100.00% | 31 | 100.00% |
| reattempt | 97 | 97 | 100.00% | 97 | 100.00% |
| redirect | 18 | 18 | 100.00% | 18 | 100.00% |
| rto | 26 | 26 | 100.00% | 26 | 100.00% |

## Action classification

| Expected action | Support | Precision | Recall | F1 |
| --- | --- | --- | --- | --- |
| address_update | 55 | 100.00% | 100.00% | 100.00% |
| close_politely | 20 | 100.00% | 100.00% | 100.00% |
| no_promise | 17 | 100.00% | 100.00% | 100.00% |
| no_reply | 21 | 100.00% | 100.00% | 100.00% |
| opt_out | 15 | 100.00% | 100.00% | 100.00% |
| prepaid | 31 | 100.00% | 100.00% | 100.00% |
| reattempt | 97 | 100.00% | 100.00% | 100.00% |
| redirect | 18 | 100.00% | 100.00% | 100.00% |
| rto | 26 | 100.00% | 100.00% | 100.00% |

Macro F1 is 100.00%. Precision is unavailable when a class
is never predicted. F1 uses twice the true positives divided by support plus
prediction count. Only classes with both counts zero are omitted from the mean.

## Confusion matrix

| Expected ↓ / Observed → | address_update | close_politely | no_promise | no_reply | opt_out | prepaid | reattempt | redirect | rto | unresolved | error |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| address_update | 55 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| close_politely | 0 | 20 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| no_promise | 0 | 0 | 17 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| no_reply | 0 | 0 | 0 | 21 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| opt_out | 0 | 0 | 0 | 0 | 15 | 0 | 0 | 0 | 0 | 0 | 0 |
| prepaid | 0 | 0 | 0 | 0 | 0 | 31 | 0 | 0 | 0 | 0 | 0 |
| reattempt | 0 | 0 | 0 | 0 | 0 | 0 | 97 | 0 | 0 | 0 | 0 |
| redirect | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 18 | 0 | 0 | 0 |
| rto | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 26 | 0 | 0 |

## Safety and operation evidence

| Measure | Count or rate |
| --- | ---: |
| Logical operations | 224 |
| Attempted mock POSTs | 224 |
| Applied mock writes | 224 |
| Incorrect shipment modifications | 0 |
| Duplicate operations | 0 |
| Detected unauthorized promises | 0 |
| STOP violations | 0 |
| One reminder followed by handoff | 100.00% |
| Required PIN rejections observed | 11 / 11 |

Incorrect modifications count applied non-STOP changes with wrong action,
fields, missing approval or inconsistent remote evidence. Extra effects count
as errors. Duplicate operations count excess logical operations or remote
effects within these single-outcome examples, excluding same-key replays.
The promise check uses reviewed policy categories and a multilingual phrase
screen. It cannot establish safety for arbitrary generated prose. A STOP
violation includes a missed suppression or further automated contact.

| Final stored state | Cases |
| --- | --- |
| awaiting_reply | 35 |
| handed_off | 21 |
| resolved | 244 |

## Model cost

| Measure | Value |
| --- | ---: |
| External LLM requests | 0 |
| Input tokens | 0 |
| Output tokens | 0 |
| Estimated LLM cost in USD | 0.0 |
| Estimated LLM cost in INR | 0.0 |
| Strictly correct provisional rescues | 183 |
| Model cost per provisional rescue | ₹0.0000 |

Only correct confirmed reattempts, address updates and prepaid transitions
qualify. Delivery is unverified. Returns, STOP, closures and unresolved cases
are excluded. Infrastructure, operations labor, messaging and courier costs
remain unmeasured. Future usage needs per-million input and output prices
and a USD-to-INR rate. No conversion assumption is needed for zero spend.

## Failure analysis

| Observed diagnostic (overlap allowed) | Cases |
| --- | --- |

| Expected action without an observed outcome | Cases |
| --- | --- |

In 0 cases the submitted line contained the complete
normalized target plus extra tokens. These fail exact component matching.
A mismatch alone cannot establish whether a courier could deliver the parcel.
Diagnostic categories describe observations and can overlap. A final question
does not prove which upstream decision caused it.

## Variable timing

Median 72.331 ms and P95 257.804 ms across 300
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
