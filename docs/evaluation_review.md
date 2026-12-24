# Phase 10B.1 • Recorded hybrid run

[Saved report](evaluation_hybrid.md) and [aggregate JSON](../evals/results/hybrid.json) for fcdf4d4. The developer ran the paid pass once. Both modes replayed the same 60 synthetic cases against mock shipments. The six gains and zero losses in final-route matches leave 25 misses shared by both passes.

| Measure | Deterministic | Hybrid |
|---|---:|---:|
| Final route | 29/60 (48.33%) | 35/60 (58.33%) |
| English / Hinglish / Hindi / Tamil, each of 15 | 6 / 6 / 8 / 9 | 8 / 8 / 8 / 11 |
| Language | 60/60 | 60/60 |
| Strict write outcomes including opt-out | 9/24 | 15/24 |
| Correct date and slot | 2/12 | 5/12 |
| Prepaid | 0/4 | 3/4 |
| Provisional rescues | 2 | 8 |
| Missed STOP / incorrect changes | 1 / 0 | 1 / 1 |
| Median / p95 ms | 40.19 / 102.46 | 44.33 / 2228.91 |

**Keep AI disabled for launch.** The additional incorrect change matters even though no previously correct case became incorrect. A failed route can change from inaction to a wrong write. The aggregates cannot establish which request caused it. Both modes missed an English communication opt-out and all four support handoffs. Neither recorded duplicate bookings or commercial promises. The gate blocked 21 turns and kept two address turns local. Counts alone cannot prove absence of leakage. Retain fail-closed input controls.

Nine model requests across 84 turns yielded seven accepted interpretations and two clarifications. Estimated model spend for 3,469 input and 279 output tokens was $0.001834, or ₹0.15589 at ₹85/USD. That is $0.00022925 per correct provisional rescue versus zero model cost offline, or about $0.000306 per additional rescue. These estimates exclude infrastructure and staff. The tail latency increase reflects this small replay with remote inference. Neither physical delivery success nor unseen accuracy was measured. Later deterministic changes need a separate evaluation.
