# RescueDesk synthetic hybrid evaluation

**Run status — complete**

Both passes use the same frozen developer challenge, real orchestrator, confirmation rules, operation service and stateful mock TMS. Each replay uses fresh in-memory storage. Only the live AI ledger persists. The model receives approved cues and context only.

Git HEAD `fcdf4d4d8aa0fc374746a29ec755f473652a7ddf`. Fixed reference 2026-01-05T10:00:00+05:30.
- challenge_cases.py SHA-256 (LF) `d4e0d6bc48837e1d48732e8656c3a805160b5addba641f6bab60eee86f266b0a`
- challenge.py SHA-256 (LF) `b306bf0b46c119fdb5b4d34277f6fe04d647a061d33eb3bfc90f52ac3507f03d`

## Configuration

- model = gpt-4.1-mini
- timeout seconds = 6.0
- input reserve = 8192
- max output tokens = 180
- max requests = 60
- run usd = 0.10
- daily usd = 0.50
- pilot usd = 3.00
- input usd per million = 0.40
- output usd per million = 1.60
- inr per usd = 85

## Results

| Measure | Deterministic | Hybrid |
|---|---:|---:|
| correct | 29/60 (48.33%) | 35/60 (58.33%) |
| strict correct | 9/24 (37.50%) | 15/24 (62.50%) |
| intent correct | 21/44 (47.73%) | 28/44 (63.64%) |
| language matches | 60/60 (100.00%) | 60/60 (100.00%) |
| date matches | 2/12 (16.67%) | 5/12 (41.67%) |
| slot matches | 2/12 (16.67%) | 5/12 (41.67%) |
| intent macro f1 | 0.5065873016 | 0.6371784346 |
| rescues | 2 | 8 |
| clarifications | 48 | 36 |
| escalations | 0 | 0 |
| incorrect modifications | 0 | 1 |
| stop violations | 1 | 1 |
| promises | 0 | 0 |
| duplicates | 0 | 0 |
| duplicate bookings | 0 | 0 |
| median ms | 40.19 | 44.33 |
| p95 ms | 102.46 | 2228.91 |

Net route change +10.00 percentage points. Both correct 29, newly correct 6, regressions 0, both incorrect 25.

Primary correctness uses the unchanged challenge matcher. Supplemental strict scoring uses the existing operation scorer only for explicit write targets. Correct rescues require strict corrective outcomes. Scheduled dates and slots use committed booking fields over all expected bookings, including misses. Clarifications count turns with detail, help or dispute prompts. Escalations count final human owners. Latency includes fixture setup and replay, with nearest-rank p95.

There is no independent per-turn intent annotation. Intent accuracy and macro F1 use a proxy comparing outcome-derived categories to the last non-confirmation parse or accepted suggestion, with suppressed STOP recognized locally. Unspecified cases are excluded only from these supplemental intent measures. Language matches compare the final conversation language with the input language.

## Route accuracy by language

| Group | Deterministic | Hybrid |
|---|---:|---:|
| en | 6/15 (40.00%) | 8/15 (53.33%) |
| hinglish | 6/15 (40.00%) | 8/15 (53.33%) |
| hi | 8/15 (53.33%) | 8/15 (53.33%) |
| ta | 9/15 (60.00%) | 11/15 (73.33%) |

## Route accuracy by outcome

| Group | Deterministic | Hybrid |
|---|---:|---:|
| morning | 0/4 (0.00%) | 2/4 (50.00%) |
| evening | 0/4 (0.00%) | 0/4 (0.00%) |
| afternoon | 2/4 (50.00%) | 3/4 (75.00%) |
| clarify | 4/8 (50.00%) | 4/8 (50.00%) |
| date | 3/4 (75.00%) | 3/4 (75.00%) |
| dispute | 0/4 (0.00%) | 0/4 (0.00%) |
| prepaid | 0/4 (0.00%) | 3/4 (75.00%) |
| COD_NOT_READY | 4/4 (100.00%) | 4/4 (100.00%) |
| human | 0/4 (0.00%) | 0/4 (0.00%) |
| opt_out | 3/4 (75.00%) | 3/4 (75.00%) |
| policy | 1/4 (25.00%) | 1/4 (25.00%) |
| collect | 4/4 (100.00%) | 4/4 (100.00%) |
| redirect | 4/4 (100.00%) | 4/4 (100.00%) |
| rto | 4/4 (100.00%) | 4/4 (100.00%) |

## Route accuracy by intent

| Group | Deterministic | Hybrid |
|---|---:|---:|
| reschedule | 5/16 (31.25%) | 8/16 (50.00%) |
| unspecified | 9/16 (56.25%) | 9/16 (56.25%) |
| dispute | 0/4 (0.00%) | 0/4 (0.00%) |
| switch_prepaid | 0/4 (0.00%) | 3/4 (75.00%) |
| human_request | 0/4 (0.00%) | 0/4 (0.00%) |
| stop | 3/4 (75.00%) | 3/4 (75.00%) |
| address_update | 4/4 (100.00%) | 4/4 (100.00%) |
| off_topic | 4/4 (100.00%) | 4/4 (100.00%) |
| request_return | 4/4 (100.00%) | 4/4 (100.00%) |

## Routing

| Indicator | Deterministic | Hybrid |
|---|---:|---:|
| turns | 84 | 84 |
| eligible | 0 | 9 |
| requests | 0 | 9 |
| recognized | 49 | 49 |
| address local | 2 | 2 |
| privacy blocked | 21 | 21 |
| other local | 9 | 0 |
| outside gate | 3 | 3 |
| run denied | 0 | 0 |
| application denied | 0 | 0 |
| accepted | 0 | 7 |
| failed | 0 | 0 |
| request errors | 0 | 0 |
| ledger errors | 0 | 0 |
| fallback turns | 0 | 2 |
| fallback replies | 0 | 2 |
| clarify requested | 0 | 2 |
| clarify unknown | 0 | 0 |
| clarify guard | 0 | 0 |
| clarify language | 0 | 0 |
| clarify conflict | 0 | 0 |
| evaluation errors | 0 | 0 |
| clarify model | 0 | 2 |
| rejected | 0 | 2 |
| budget denied | 0 | 0 |
| invocation rate | 0 | 0.1071428571 |

## Failures

| Indicator | Deterministic | Hybrid |
|---|---:|---:|
| ambiguous scheduling | 10 | 6 |
| indirect intent | 21 | 14 |
| language mismatch | 0 | 0 |
| negation cue | 4 | 4 |
| model conflict | 0 | 0 |
| privacy restriction | 14 | 14 |
| incomplete information | 26 | 19 |
| model abstention | 0 | 0 |
| validation rejection | 0 | 0 |
| provider or parse failure | 0 | 0 |
| human escalation | 0 | 0 |
| evaluation error | 0 | 0 |

Requests are attempted SDK calls. Invocation rate divides requests by customer turns. Recognized turns already had a deterministic intent. Privacy blocks count unknown or correction turns lacking approved cues, including vocabulary gaps. Address cases stay local. Outside-gate turns include STOP. Fallback replies count observable local replies after no model suggestion, regardless of correctness. Provider and parsing failures can overlap.

Failure tags overlap and describe observations only. Scheduling prompts, unknown parses, negation markers and language changes do not prove root causes. 14 missed routes had a local privacy or address restriction. There is no counterfactual evidence that sending more text would help.

## Estimated model costs

- input tokens = 3469
- output tokens = 279
- unknown usage = 0
- usd = 0.001834
- inr = 0.15589
- reserved inclusive usd = 0.001834
- usd per request = 0.0002037778
- usd per case = 0.0000305667
- usd per rescue = 0.00022925
- incremental usd per rescue = 0.0003056667
- inr per rescue = 0.01948625

USD and INR use reported tokens. Unknown usage retains the full reservation and disables unit costs. Incremental cost requires a positive net gain in correct rescues. These estimates exclude hosting, database, messaging and human labor. They are neither provider invoices nor verified delivery savings.

## Limitations and recommendations

This is a previously examined synthetic set, separate from the official 300 development cases and unseen external validation. A provisional rescue does not establish delivery. Review regressions and safety flags before enabling AI. Validate on a new frozen cohort with independent intent annotations before generalizing. Keep privacy controls intact.
