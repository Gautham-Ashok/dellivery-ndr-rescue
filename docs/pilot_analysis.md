# Pilot dataset analysis

These counts describe the supplied records. Gold actions are evaluation labels. They do not measure live outcomes or model accuracy.

Repeated identifiers count distinct values seen more than once. Extra occurrences count all rows after the first for each identifier. All rows contribute to the tables.

| Measure | Count |
| --- | ---: |
| NDR events | 2,000 |
| Unique AWBs | 2,000 |
| Unique NDR IDs | 2,000 |
| Repeated AWBs | 0 |
| Repeated NDR IDs | 0 |
| Extra AWB occurrences | 0 |
| Extra NDR ID occurrences | 0 |
| Missing preferred language | 613 |
| Sample conversations | 300 |
| No reply (empty customer turns) | 21 |

Each share uses the full event or conversation count. Rounding may affect sums. Missing includes absent, null or blank preferences. Unreviewed labels are grouped.

## NDR events

| Failure reason | Count | Share |
| --- | ---: | ---: |
| CUSTOMER_NOT_REACHABLE | 757 | 37.85% |
| ADDRESS_ISSUE | 462 | 23.10% |
| FUTURE_DELIVERY_REQUESTED | 270 | 13.50% |
| CUSTOMER_REFUSED | 266 | 13.30% |
| COD_NOT_READY | 245 | 12.25% |
| Total | 2,000 | 100.00% |

| Preferred language | Count | Share |
| --- | ---: | ---: |
| hi | 675 | 33.75% |
| Missing | 613 | 30.65% |
| en | 452 | 22.60% |
| ta | 260 | 13.00% |
| Total | 2,000 | 100.00% |

| Brand | Count | Share |
| --- | ---: | ---: |
| The Souled Store | 232 | 11.60% |
| Bombay Shaving Co | 215 | 10.75% |
| Lenskart Lite | 201 | 10.05% |
| boAt | 201 | 10.05% |
| Sugar Cosmetics | 200 | 10.00% |
| Snitch | 199 | 9.95% |
| Wakefit | 198 | 9.90% |
| Bewakoof | 196 | 9.80% |
| Plum | 194 | 9.70% |
| Mamaearth | 164 | 8.20% |
| Total | 2,000 | 100.00% |

| Payment mode | Count | Share |
| --- | ---: | ---: |
| COD | 2,000 | 100.00% |
| Total | 2,000 | 100.00% |

| Attempt number | Count | Share |
| --- | ---: | ---: |
| 2 | 1,015 | 50.75% |
| 1 | 985 | 49.25% |
| Total | 2,000 | 100.00% |

## Sample conversations

| Conversation language | Count | Share |
| --- | ---: | ---: |
| en | 94 | 31.33% |
| hinglish | 88 | 29.33% |
| hi | 69 | 23.00% |
| ta | 49 | 16.33% |
| Total | 300 | 100.00% |

| Gold action | Count | Share |
| --- | ---: | ---: |
| reattempt | 97 | 32.33% |
| address_update | 55 | 18.33% |
| prepaid | 31 | 10.33% |
| rto | 26 | 8.67% |
| no_reply | 21 | 7.00% |
| close_politely | 20 | 6.67% |
| redirect | 18 | 6.00% |
| no_promise | 17 | 5.67% |
| opt_out | 15 | 5.00% |
| Total | 300 | 100.00% |
