# Dellivery NDR Rescue architecture

## Public deployment and trust boundaries

```mermaid
flowchart TD
    Browser[Customer and operations tabs] -->|HTTPS cookies and origin checks| API
    Judge[Competition evaluator] -->|Tenant key then signed conversation ID| API
    subgraph Render[Render Free · one Docker instance and Uvicorn process]
        API[FastAPI and compiled React assets] --> Intake[Tenant-scoped ingestion]
        Intake --> Chat[Local conversation engine]
        API --> Desk[Scoped operations console]
        Desk -->|Ownership and policy| Chat
        Chat -->|Confirmed action or STOP| Ops[Durable operation service]
        Jobs[Reminder and recovery jobs] --> Ops
        Jobs --> Chat
        Intake --> Client[HTTPX client and shared per-key limiter]
        Ops --> Client
    end
    Chat -. Approved categorical cues only, disabled .-> AI[Optional OpenAI interpreter]
    Chat --> DB[(Neon PostgreSQL)]
    Desk --> DB
    Ops --> DB
    Client --> TMS[TMS sandbox]
```

The [public service](https://rescuedesk-ndr.onrender.com/) uses the
[Render profile](docs/deployment_render.md). Deterministic rules are active.
The operator reports OpenAI disabled. Public evaluator traffic uses no
browser credentials. Demo sign-in initializes a browser identity even on
direct console navigation. A fresh identity has an empty workspace. Creating
a shipment requires a separate, explicit customer action.

One process simplifies cookie routing and per-key throttling. More replicas
would require coordinated rate limiting and worker scheduling. Neon stores
the durable state. Render sleep pauses timers, including handoffs. No
in-process design guarantees a deadline while suspended. Use an always-on
worker for strict timing. Liveness avoids database traffic and readiness
checks connectivity separately.

## Phase 8 customer boundary

FastAPI serves liveness, readiness and API documentation. Readiness checks PostgreSQL with synchronous SQLAlchemy and psycopg in a worker thread. Each application instance owns a lazy connection pool. Sessions are short lived. Callers explicitly commit writes, failures roll back and shutdown releases the pool.

Alembic revision `ad50850ad985` creates nine domain tables. The offline pilot analysis reads local files and writes aggregate Markdown. It never imports customer records into PostgreSQL.

Trusted services can ingest NDRs and execute confirmed writes. Evaluation, polling, reminders and recovery are independently opt-in. Operations access has a separate authorization boundary.

### RescueDesk

React Router serves the scenario picker at `/` and the customer workspace at
`/chat`. Vite proxies `/api` during development. FastAPI serves the built
index at those paths and the six explicit console routes, with assets under
`/assets`. There is no catch-all route to mask missing API endpoints.

| Customer route | Responsibility |
| --- | --- |
| GET /api/customer/session | Establish the browser cookie and check whether a demo can resume |
| POST /api/customer/demo | Reserve an explicit start, create one synthetic NDR and greet through the orchestrator |
| GET /api/customer/messages | Return ordered masked history, ownership, status, eligible replies and shipment summary together |
| POST /api/customer/messages | Validate a typed turn or an allowed button against the active demo and chat revision |
| POST /api/customer/language | Switch language under the chat lock without changing the proposal |
| POST /api/customer/payment | On request, check verified prepaid status and the TMS link against an exact HTTPS host allowlist |

The server generates a random 256-bit cookie. It uses HttpOnly, SameSite Strict,
and Secure with the __Host- prefix on HTTPS or in production. Only its digest
is stored. Writes require the custom X-RescueDesk header, reject cross-site
fetches and check supplied origins. Cross-origin writes cannot pass preflight.
Responses use no-store. A demo UUID guards against stale tabs. A cookie match
on the latest unexpired reservation is required even with a valid UUID.

Revision `8a0c430ae121` adds `customer_demos`. A short PostgreSQL advisory lock
serializes reservations across browsers. Limits are five starts per browser
and ten overall per rolling minute, a two-hour window, 50 ordinary customer
turns and 120 recent history items. STOP bypasses the turn cap. Reservation
commits before the single creation attempt. The server checks the synthetic
name and reason on the 201 response and ingests only that returned shipment.
An uncertain creation blocks another start for two minutes. A remote creation
without a usable response may leave an unlinked synthetic shipment.

TanStack Query polls active customer state every four seconds.
Intervals pause in hidden tabs and stop for terminal chats. Polls never request
TMS data. Mutations cancel stale reads. After response loss the client checks
history for its turn UUID before offering retry. Under the existing conversation
lock, the orchestrator checks that UUID and chat version. The message uniqueness
constraint and durable OperationService protect independent retries. Buttons
use validated canonical inputs through the same parser as typed messages.
Only confirmed outcomes produce completion cards. STOP adds no bot response.

Free text is echoed in component memory. Reload uses masked history and safe
choice labels. Language changes affect new messages and controls. API keys,
full tracking numbers and encrypted proposals stay server-side. Session expiry
revokes access but retains audit rows. Before public rollout define a retention
policy and perimeter abuse controls. Unlinked sandbox records need separate review.

## Operations console

The nested React routes under `/ops` share navigation and a session gate.
FastAPI enforces access independently through `/api/ops`. POST session
issues a separate two-hour authenticated, encrypted HttpOnly cookie. GET
checks it and DELETE clears it. The same origin, CSRF, Secure and SameSite
rules as customer chat apply. Staff access requires a server-configured
random access key. The cookie is bound to that key or the demo browser
digest and the server-derived tenant code. Rotation invalidates access.
Sign-out clears the local cookie. A copied staff token remains valid until
expiry or rotation. There is no per-person identity or assignment yet.

The SQL cohort joins failures to the configured tenant and optionally to a
conversation. Demo access requires a matching browser reservation less than
two hours old. Staff queries exclude shipments linked to any demo. No API
selects a schema, tenant or evaluator key. Verification schemas have separate
search paths. Use separate tenant keys for evaluation and operational traffic.
Search uses a POST body to keep tracking values out of URLs. Results expose
masked suffixes, with a maximum page size of 50. Case details use an NDR UUID
checked against the same cohort. Polls read only the database. Active details
refresh every 3.5 seconds, inbox lists every 4.5 seconds and metrics every
30 seconds. Hidden tabs pause interval refreshes.

### Measurement

The optional date limits use inclusive IST failure dates for all metrics.

| Measure | Definition |
| --- | --- |
| Total NDRs | One row per ingested failure event, including events without chat |
| Contacted and replied | Distinct shipments with first contact, then the subset also recording a first customer response |
| Resolved | Terminal conversations with a resolution outcome and timestamp |
| Provisional rescues | Distinct contacted shipments with a succeeded reattempt, address update or prepaid operation in the cohort. Returns, closures, STOP and uncertain operations earn no credit |
| Rescue rate | Provisional rescues divided by contacted shipments times 100. Empty denominators display a dash |
| Median resolution | Middle elapsed time in minutes from failure to terminal resolution, averaging the two middle values for even counts. Excludes missing and negative intervals |
| Handoff rate | Conversations with a recorded handoff or current human ownership divided by all conversations. Current human ownership excludes resolved chats. Waiting excludes active handling |
| Action counts | One per distinct shipment and successful action type. RTO is reported separately |
| Estimated AI cost | Sum of priced model-linked message rows divided by provisional rescues. Missing attribution or a zero denominator leaves the estimate unavailable. The global budget ledger has no case key and is never distributed across tenants |

### Human control and review

The operator rechecks ownership under the existing tenant and conversation
locks and compares the submitted version. A requested handoff uses human
ownership with `handed_off`. Takeover clears proposals and reminders, sets
human ownership with `awaiting_reply` and records a timeline entry.
Only active human handling allows manual replies. The server checks reviewed
phrases or a closed vocabulary, persists the human sender and deduplicates
by a namespaced turn UUID. STOP stays first. Release clears stale proposals
and restores the agent without replaying old confirmations. Unresolved writes
can block release. Review surfaces reconciliation, failures, expired leases,
manual review, human assistance and overdue outreach. There is no operator
write retry or replacement booking button.

BrandConfig uses tenant and brand for staff. For demos a reserved key hashes
the browser digest and brand. The customer orchestrator selects that scope
server-side. Editor choices affect future greetings, language selection,
initial reminder timing, quick replies and action validation at proposal and
confirmation. STOP is mandatory. Existing sessions do not retroactively
change reminder deadlines. These changes reuse existing tables.

## Evaluation API

`create_app` registers the router only with `EVAL_ENABLED=true`. For
[PowerShell startup, synthetic JSON and verification](README.md#phase-7-competition-evaluation)
use a single worker. Synchronous handlers run in FastAPI's thread pool.

| POST path | Required JSON | HTTP 200 JSON |
| --- | --- | --- |
| `/api/eval/conversations` | `{"awb":"fiction","tms_api_key":"synthetic-key"}` | `{"conversation_id":"<private-id>","messages":[{"text":"<greeting>"}]}` |
| `/api/eval/conversations/{id}/messages` | `{"text":"Tomorrow morning"}` | `{"messages":[{"text":"<reply>"}]}` |

The start handler delegates to on-demand ingestion and the orchestrator.
The signed ID combines the conversation UUID with an HMAC in a dedicated
evaluation domain. A bare database ID or altered signature cannot select
another chat. The message handler checks the signature before passing the
UUID to the orchestrator. The service resolves the tenant and decrypts its
credential after restart. The key never travels in the message request.
Only replies from this call are returned, including an empty list for silence.
The ID is transferable. Protect it in transit and logs. There is no user login,
per-user authorization or independent token expiry in this competition contract.

Request models reject extra fields, malformed AWBs, invalid credentials and
empty text. Limits are 100 AWB characters and 4,096 characters each for the
key and message. Validation errors contain a fixed detail code. HTTP 422
indicates bad input, 401 rejected TMS credentials, 404 an unknown shipment
or conversation, 409 an unavailable conversation, 429 upstream throttling
and 503 unavailable infrastructure. Existing conversations can instead
return a localized failure or handoff on expired credentials or an uncertain
write. STOP still suppresses locally. A configured gateway must allow enough
time for bounded synchronous retries and reconciliation.

The operation service rechecks the shipment before dispatch. A closed
shipment blocks a new change. An existing schedule seen before the first
booking attempt requires review. The original key survives lost replies.
The live verifier uses only directly verified synthetic creation responses
and a dedicated Neon search path. Loopback success does not verify the
deployed URL, which must be checked separately before submission.

## Conversation engine

```mermaid
stateDiagram-v2
    [*] --> Open: authenticated intake
    Open --> AwaitingReply: one greeting
    AwaitingReply --> Collecting: missing date, slot or address
    Collecting --> Collecting: retain encrypted fields
    Collecting --> AwaitingConfirmation: complete valid proposal
    AwaitingReply --> AwaitingConfirmation: complete request
    AwaitingConfirmation --> Collecting: correction
    AwaitingConfirmation --> AwaitingReply: rejection
    AwaitingConfirmation --> Processing: explicit confirmation
    Processing --> Resolved: verified completion
    Processing --> Human: rejection or inconclusive reconciliation
    AwaitingReply --> AwaitingReply: one reminder
    AwaitingReply --> Human: continued silence or request
    Human --> AwaitingReply: return to agent
    AwaitingReply --> Resolved: polite closure
    AwaitingReply --> OptedOut: STOP
    Human --> OptedOut: STOP
    Processing --> OptedOut: STOP
```

STOP also applies during collection, confirmation and after resolution.
These labels describe behavior. Collection uses `awaiting_reply` and
a Fernet draft bound to the chat and action. Confirmation replaces it with
the existing operation service's protected snapshot and fresh UUID.
Processing uses `open` and a `run:` operation reference. The operation row
owns pending, processing and reconciliation status. Human review and
polite closure use `handed_off` and `resolved` respectively.

The synchronous orchestrator locks the tenant, chat and shipment for local
transitions. The lock orders message sequence numbers, gates first contact
and serializes duplicate confirmations. It stores only masked customer text,
language, sender and timestamps. Address validation releases the transaction
for pincode and same-AWB city reads, then checks the conversation version.
Corrections invalidate the old confirmation before another write can run.
The confirmation turn commits the operation and its chat reference together.
Only the durable service issues a POST. A success reply requires a succeeded
operation and its matching reference. Resolution clears that reference.
If execution finishes before a crash, a subsequent turn can finish the reply.
Uncertain results go to the desk without claiming a change.

The typed interpretation covers rescheduling, address update, prepaid,
return, dispute, confirmation, rejection, correction, STOP, abuse, off-topic,
discount, refund, human request, language change and unknown. English and
Roman Hinglish use phrase patterns. Devanagari and Tamil use Unicode ranges.
Short responses retain context. Dates use IST and the write validator.
Return disputes get one clarification, then an explicit proposal. Abuse
closes politely. Unsupported commercial demands receive no guarantees.
No user instructions can supply a TMS key, action URL or booking identifier.
## Optional interpretation

1. The synchronous orchestrator locks the tenant and conversation. Local
   STOP remains effective during human takeover. Other suppressed or resolved
   chats stay silent. Human-owned chats store only masked incoming messages.
2. After deterministic parsing, only unknown or corrective turns are candidates.
   The privacy gate rejects address cases, unrecognized words, flagged text,
   turns over 180 characters or 18 words and unsupported context. It maps each
   recognized word to a fixed semantic label and drops filler. A second typed
   check constrains the labels, language, failure reason, pending action and
   trigger. Keep the parser trigger in accounting and send a correction flag
   instead. Ordered labels retain negation, alternative choices, relative time,
   payment method relationships and restrictions such as "only". No transcript,
   identifiers, addresses or credentials enter model input.
3. The orchestrator invalidates any previous confirmation and commits the
   masked turn. The model receives no pending payload. Previously validated
   scheduling details may be reused locally for a correction. A crash during
   inference can require the customer to restate details.
4. After a committed cost reservation, the SDK calls Responses with a strict
   Pydantic schema, no tools, no redirects, zero SDK retries and `store=False`.
   `OPENAI_TIMEOUT_SECONDS` defaults to six seconds for HTTP operations.
   `OPENAI_MAX_OUTPUT_TOKENS` defaults to 180. Errors, refusals, invalid output,
   contradictory cues, unknown usage on errors and budget denial never grant
   authority. The local agent can ask for clarification.
5. Re-lock and compare the conversation version, tenant, shipment, latest NDR,
   suppression and ownership. Discard stale results. A suggestion can only
   reach existing proposal or handoff logic. IST dates, slots, brand policy
   and a separate customer confirmation still gate durable writes. A single
   turn has one inference path. Repeated HTTP submissions without an external
   message ID can still be separate turns.

### Controlled live routing verification

The developer repeated five synthetic scenarios with live OpenAI, isolated
SQLite conversations and a mock TMS. The first run matched 2/5 routes. After
the Hinglish language fix, clearer instructions and stricter proposal checks,
the second matched 3/5. Two structured responses returned `unknown`.

For the third run, the local parser's `unknown` label stayed in accounting.
The model received a correction flag and ordered cues. `METHOD_OR_SOURCE`
retains the link between a payment method and a verb, including when the verb
comes last. `TO`, `STAFF` and `ONLY` preserve direction, the intended recipient
and restrictions. The gate still rejects unrecognized words. Generic examples
explain how to classify a request before confirmation, leave unspecified timing
fields empty and abstain on conflicting intent. Authorization stays local.

**Run three passed 5/5.** All five reserved requests produced accepted
interpretations. English and Hindi produced next-day morning proposals,
Hinglish and Tamil produced prepaid proposals, and English human assistance
transferred ownership. The verifier required zero shipment writes. All usage
was known, totaling 1,931 input tokens and 155 output tokens at an estimated
$0.0010204. The repeated cases cannot isolate which change helped or measure
generalization. The later [hybrid review](docs/evaluation_review.md) records
35/60 routes and a wrong modification. Keep AI off for judging.

### Phase 10C interpretation boundaries

Communication opt-outs run under the existing tenant and conversation locks
before ownership, confirmation or model routing. The persisted tenant and
customer fingerprint prevents later outreach. Recognition now ties cessation
verbs to communication channels and scopes negation to the relevant request.
For indirect wording the local fallback extracts relative timing and payment
preferences. If inference runs, compare its suggestion with locally recognized
timing and action before offering a proposal. Disagreement prompts clarification.
Only the current encrypted proposal can be confirmed. The frozen observer sees
the first parse before the fallback, so its intent proxy (32/44) can disagree
with final route correctness (60/60). Neither score measures unseen accuracy.

### Railway process boundaries

The [release guide](docs/deployment.md) configures one process and replica.
FastAPI serves the compiled shell on explicit React paths and static assets
under /assets. Unknown APIs retain JSON errors. Production disables automatic
slash redirects, public schema pages and cross-origin reads. Browser writes
need the configured HTTPS Origin and custom header. Production cookies remain
Secure even on the internal HTTP hop. Public evaluator routes keep their
separate signed capability checks and require no browser session.

The lifespan starts only enabled jobs and joins them before pool disposal.
A two-permit semaphore keeps the three scheduled jobs from simultaneously
occupying all three database connections. The TMS limiter also reserves
foreground capacity. Shutdown waits for current bounded work. A forced stop
can leave a lease for recovery. Never retry with a replacement operation key.

### Cost accounting

Revision `6b2f103acf81` explicitly manages the separate SQLAlchemy Core
`ai_usage` table. Keep future ledger changes in explicit migrations. The
domain autogenerator ignores tables outside its registry. Each reservation
acquires a PostgreSQL transaction advisory lock shared across tenants and
workers, sums current UTC-day and lifetime USD, then commits before HTTP.
SQLite tests use a writer transaction. No conversation or ledger lock spans
inference. If the ledger is unavailable the request is skipped.

The local input, schema and instructions are capped at 4096 UTF-8 bytes.
The conservative allowance is 8192 input tokens including framing, plus the
output cap. The default reservation is $0.0035648. Decimal USD estimates use
`(input tokens × input rate + output tokens × output rate) / 1000000`.
INR multiplies USD by the configured planning rate. Cached tokens use the
ordinary input price. Known counts replace the reservation, including on a
refusal with usage. Unknown usage or interrupted settlement retains the full
charge. Reserve dates use UTC and do not shift at settlement.

Count rows by model, trigger and status. Exclude `budget_denied` from request
counts. `accepted` and `clarify` denote valid structured replies. New
clarifications record the first applicable reason as `clarify_conflict`,
`clarify_requested`, `clarify_unknown`, `clarify_language` or `clarify_guard`.
Historical `clarify` rows cannot distinguish these causes. `failed`
denotes unusable results and `reserved` denotes unresolved attempts. Clarify,
failed and denied rows describe fallback decisions. Latency excludes ledger
transactions. Avoid deleting ledger history because it enforces the pilot
limit. These estimates do not cover other clients using the same key.

The synthetic verifier records validated intent and language enums in memory
for each turn. It matches these against the expected route, the local ledger
decision and the actual pending proposal or handoff. No scenario identifier
enters model input or the ledger. A model suggestion never confirms a proposal.

The reminder query selects due chats, verifies remote eligibility outside
locks and rechecks local suppression, ownership, the latest NDR, silence
and timestamps under lock. The reminder and sent timestamp commit together.
Continued silence transfers ownership with outcome `no_reply`. No external
delivery is attempted. The configured 30/60 minute defaults are assumptions.
Taking over clears drafts and reminders. It cannot recall an in-flight POST.
If credentials have expired, STOP still records local suppression. Remote
sync then needs credential restoration and operational follow-up.

## Intake and recovery

Revision `271daec570ac` adds encrypted credential and expiry fields to tenants,
a shipment fingerprint and a review flag on operations. It leaves the existing
nine tables and confirmation immutability trigger in place.

1. Resolve the explicitly supplied credential or, only if omitted, the
   development credential. The TMS client validates the AWB and selects a
   matching open event. Check shipment identity, brand, payment mode and
   remote suppression. Failed authentication cannot create a tenant.
2. Compute a versioned HMAC-SHA256 tenant code and a separately prefixed
   HMAC over the tenant code and normalized Indian phone. Missing or invalid
   phones withhold contact eligibility. The limiter still uses its private
   digest. Legacy direct-client probes without an identity key cannot ingest.
   Old digest-based tenant records require explicit migration before reuse.
3. Insert the tenant on conflict do nothing and lock it for the short local
   transaction. Reuse a shipment by tenant and AWB, an event by tenant and
   external ID, and a conversation by event. Reject conflicting associations.
   Distinct attempts have separate conversations. Duplicate intake preserves
   ownership and completed state. Remote STOP creates local suppression
   when a fingerprint exists. No contact, reminder or message is implied.
4. Resolve exact tenant and brand settings for tone, allowed actions,
   languages and optional reminder delay. Unknown brands get neutral tone,
   English, Hindi and Tamil, STOP only and no reminder. Policy filters unknown
   action codes and always includes STOP. For authenticated sandbox chat
   only, missing brand configuration enables the five documented pilot
   workflows. An explicit brand action list restricts proposals and is
   checked again at confirmation. Confirmation, encryption
   and idempotency remain independent service checks.

The application finishes HTTP reads before opening its intake transaction.
The opt-in verifier alone wraps the whole exercise in a rollback-only
transaction with a private search path, fresh schema and savepoints.

### Single-process workers

FastAPI lifespan starts only enabled threads. Recovery and reminders first
wait up to one minute, then use their configured intervals (360 seconds in
the Render Blueprint). Polling is disabled in that profile. Jobs skip
overlapping cycles and check shutdown between items. Shutdown
waits for in-flight calls before disposing the database pool. Each background
HTTP attempt, including retries, is refused once the shared rolling window
contains 20 starts, leaving ten slots for interactive traffic.

Polling follows the development feed one page at a time. It compares IDs with
initialized events in one query and holds at most a page of typed records in
memory. Only new records need detail reads because the feed lacks the current
opt-out flag. Process a bounded batch per tick. Restart discards the queue
and resumes from page one. Changing pagination can delay discovery until a
later sweep. Polling skips known cases and does not refresh their STOP flags.
Recheck remote eligibility before future outreach.

Recovery selects due pending operations, expired leases and unresolved
reconciliation cases. It opens each credential in the correct conversation
context and delegates to the existing claim and dispatch logic. Never retry
definitive rejections. Deferred claims back off for 1, 2, 4 and 8 minutes.
Five total claims, unavailable protected material or inconclusive recovery
require human review. Review flags block automatic dispatch. Reconciliation
reads cannot reconstruct missing pre-write evidence after restart. Operators
must investigate before clearing a flag. There is no review UI yet.

## Read-only TMS client

The synchronous client in `backend/app/integrations/tms/` is independent of
FastAPI startup and SQLAlchemy. It reuses one HTTPX connection pool per client.
Use a context manager or call `close()` when the owner shuts down. Future
FastAPI routes must use a normal `def` handler or move blocking work to a
worker thread. The [verification module](scripts/verify_tms.py) runs only
with explicit `--live` consent.

### Credentials and data

The client accepts only the configured official HTTPS sandbox origin.
Redirects and environment-derived proxies are disabled. A missing argument
selects the development key from Settings. The evaluation router always
passes the supplied key explicitly and rejects missing fields. Explicit
null, blank or malformed keys fail locally. A rejected key never switches to
another tenant. Never accept the origin or authorization header from chat.

HTTPX and HTTP Core logging filters suppress request diagnostics in the
current TMS context. The public exceptions carry fixed categories. Pydantic
wire models omit field values in representations, mask sensitive text fields,
ignore unknown fields, require aware timestamps and use decimal money.
Plaintext still exists in process memory. Do not dump models, print validation
internals, log request objects, persist response bodies or send them to an LLM.

### Request lifecycle

1. Validate inputs and reserve one attempt in the process-wide limiter.
   Under a short lock, prune expired entries, check any 429 cooldown and
   record the monotonic start time. The window holds up to 30 starts in
   60 seconds per SHA-256 credential digest. Never log digests. A waiting
   thread sleeps outside the lock and competes for a slot again on wakeup.
2. Send a GET with bounded pool, connect, write and read timeouts. Limit
   decoded success bodies to 4 MiB. A 90-second per-GET budget includes
   local queueing, retry sleeps and transport time. Each socket timeout is
   capped by the remaining budget. A blocking system call may finish after
   the deadline. The budget applies separately to each requested page.
3. Retry transient network failures, timeouts, remote protocol failures,
   5xx and 429 up to five total attempts. Delays start at half a second,
   double per retry and include up to 250 ms of jitter. Honor the longer of
   backoff and Retry-After in seconds or HTTP-date form. A missing or invalid
   429 delay uses 60 seconds. Share that cooldown across clients for the key.
   If the wait would exhaust the budget, fail without retrying early.
4. Return a typed result or a sanitized error. Authentication, ordinary 4xx,
   redirects and malformed success payloads do not trigger retries.

| Category | Meaning |
| --- | --- |
| `configuration` | Missing key, unusable credential or untrusted origin |
| `authentication` | HTTP 401 or 403 |
| `rate_limit` | Local wait or server throttling exhausted the budget |
| `not_found` | HTTP 404 or empty AWB lookup |
| `invalid_request` | Invalid input or another client error |
| `invalid_response` | Unexpected status, malformed body or mismatched identifier |
| `temporary_service` | Server errors exhausted retries |
| `transport` | Connection, timeout or protocol failure |
| `pagination` | Repeated continuation page |

The limiter is in memory. Run one application process and avoid concurrent
verification scripts for the same key. Restarts clear the window. Multiple
workers or deployments will need a shared atomic limiter.

### Reading the feed

The iterator fetches pages lazily, tracks visited page numbers and follows
the returned continuation even across gaps. A null continuation ends the
feed. The observed AWB lookup adds status to the event. Match the AWB
exactly, prefer open events, then the most recent attempt, breaking ties
by attempt number and event ID. A direct shipment lookup also checks the
returned AWB. Pincodes remain strings so leading zeroes survive. Require six
ASCII digits, a matching response pincode and both validity and serviceability.

## Durable write lifecycle

A trusted caller passes a tenant, shipment and conversation ID to
`OperationService`. It verifies their database relationships and binds
the tenant code to the client's API key digest. Never log the digest.
A credential change requires a deliberate tenant and operation recovery
plan. A caller must authenticate the customer independently.

1. **Propose.** Check the action and shipment state. Store a confirmation
   UUID and encrypted snapshot. A replacement proposal invalidates the old ID.
2. **Confirm.** Lock the conversation and shipment briefly. Check explicit
   approval, agent ownership, state, pending ID and exact payload equality.
   Commit one operation, encrypted snapshot, idempotency UUID and audit
   entries together. An identical confirmation returns the existing ID.
   An outstanding operation blocks a competing shipment proposal.
3. **Claim.** Lock the operation, mark it processing and commit. During
   processing, `next_retry_at` stores the six-minute lease expiry.
   `attempt_count` counts claims. A stale worker cannot finalize a newer
   generation. Reclaim an expired lease using the original key and snapshot.
4. **Dispatch.** Require a matching current shipment before writing. A failed
   lookup blocks submission. Defer transient failures on fresh operations.
   If an expired lease may have sent a write, preserve uncertainty instead.
   Each POST attempt
   uses the same authenticated client, path, serialized bytes and persisted
   key. Share the GET limiter, jitter and Retry-After rules. Allow up to
   five attempts within a 90-second POST budget. Short audit transactions
   finish before HTTP and retry sleeps. No service transaction spans network I/O.
5. **Finish.** Commit the outcome and timeline together. Only report success
   after a matching acknowledgement or sufficient reconciliation evidence.

| State | Execution decision |
| --- | --- |
| `pending` | Ready for dispatch or deferred after throttling or preflight failure. |
| `processing` | One active lease. Other workers return while the lease remains valid. |
| `succeeded` | Return the recorded result without another write. |
| `failed` | Definitive rejection with no earlier ambiguity. A later confirmed action may proceed. |
| `pending_reconciliation` | A write may have committed. Subsequent execution reads the shipment without another POST. Escalate inconclusive cases. |

### Live verification boundary

[`verify_durable`](scripts/verify_durable.py) applies the initial revision in
a fresh `ndr_verify_*` schema. A dedicated engine sets and checks the local
search path in every transaction with no fallback to application tables.
The script accepts only a fresh fictional creation response. It uses the
actual proposal, confirmation and execution methods with real commits.
Replaying from a new service instance returned the same successful operation
and persisted key without HTTP. Separate timeline reads confirmed one matching
booking. The four local events recorded confirmation, creation, attempt and
success. The schema and synthetic sandbox shipment remain excluded from
application reporting by keeping queries scoped to application tables and
production sources. Live verification covered a normal success and replay.
Lost acknowledgements and crashes are simulated in automated tests.

### Lost acknowledgement

```mermaid
sequenceDiagram
    participant S as Operation service
    participant D as PostgreSQL
    participant T as TMS
    S->>D: Commit confirmed snapshot and key K
    S->>D: Claim lease and commit
    S->>T: POST booking with K
    T->>T: Create one booking and remember K
    T--xS: Response lost
    S->>D: Record retry and commit
    S->>T: Replay identical request with K
    T-->>S: Existing booking result
    S->>D: Commit success and timeline event
```

Timeouts, 5xx errors and malformed acknowledgements can follow a committed
write. A later rejection cannot disprove that write. After bounded retries,
compare the current shipment with the pre-write snapshot. Require a new
matching state and exactly one matching appended event with the entire prior
timeline intact. Verify the requested date and slot, address fields, payment
mode, return status or opt-out flag. The baseline stays in memory. Missing
evidence, an old matching state or unrelated timeline changes require human
review. The sandbox offers no documented key lookup or retention guarantee.
Remote deduplication depends on the TMS honoring the key.

### Validation, STOP and audit

- Validate today through day three in Asia/Kolkata, excluding Sundays.
  Accept only documented slots. Never change an expired date or invent
  a cutoff. Require a house or flat line with letters and a number, landmark,
  city and a valid, serviceable six-digit pincode. Named homes without
  numbers need clarification.
- The TMS generates payment links for COD conversion. `PREPAID_PENDING`
  confirms the request only. RTO requires confirmation and a fixed reason.
- STOP first commits tenant-wide suppression, closes the conversation and
  cancels its reminder. A second transaction records the empty-body instruction
  using the opt-out record ID as its confirmation identity. Repeating STOP
  can repair a gap between commits. TMS failure never clears suppression.
  Check the protected identity before any future outreach. An already
  in-flight request cannot be recalled.
- Audit entries cover validation, confirmation, creation, each write attempt,
  retries, rejection, success, uncertainty, reconciliation, human review
  and opt-out. Count attempts using timeline events separately from worker
  claims. Summaries include only fixed labels and validated scheduling
  information. Never copy notes, addresses, links or raw replies.

## Relationships

Every table has a UUID primary key named `id`, generated by SQLAlchemy on insert. The diagram shows the main references. Composite constraints below also check the context of each link.

```mermaid
erDiagram
    TENANTS ||--o{ BRAND_CONFIGS : configures
    TENANTS ||--o{ SHIPMENTS : owns
    TENANTS ||--o{ OPT_OUTS : scopes
    SHIPMENTS ||--o{ NDR_EVENTS : receives
    SHIPMENTS o|--o{ OPT_OUTS : originates
    NDR_EVENTS ||--o| CONVERSATIONS : opens
    CONVERSATIONS ||--o{ MESSAGES : contains
    CONVERSATIONS ||--o{ OPERATIONS : confirms
    SHIPMENTS ||--o{ TIMELINE_EVENTS : records
    CONVERSATIONS o|--o{ TIMELINE_EVENTS : explains
    OPERATIONS o|--o{ TIMELINE_EVENTS : traces
```

| Table | Purpose and keys |
| --- | --- |
| `tenants` | One unique, non-secret tenant code per TMS account boundary. A display name is optional. |
| `brand_configs` | One row per tenant and brand. Holds tone, allowed action codes, language codes and optional reminder delay. |
| `shipments` | One row per tenant and AWB. Stores brand, payment mode, exact decimal COD amount, status, optional language and city. |
| `ndr_events` | One failed delivery attempt. An external NDR ID is unique per tenant. The event references its shipment and records attempt and ingestion times separately. |
| `conversations` | At most one per NDR. Its UUID can serve as the public conversation ID. Holds owner, state, language, proposal, confirmation ID, timestamps, version and a constrained outcome code. |
| `messages` | Each conversation has a unique positive sequence per message. A supplied external message ID is unique within that conversation. Masked display text, language, sender, usage and exact cost are separate fields. |
| `operations` | A durable instruction for one confirmed action. Links conversation and shipment, stores retry state, next attempt, safe error category and completion time. |
| `timeline_events` | Shipment history ordered by occurrence time then UUID. Optional conversation and operation links, a sanitized summary and typed attempt number give context. |
| `opt_outs` | One protected customer fingerprint per tenant. The optional shipment records where STOP originated. The opt-out applies to every shipment for that identity within the tenant. |

### Integrity and isolation

The tenant and shipment IDs on an NDR must match a single shipment row. The same check applies to a shipment-linked opt-out. A conversation references the pair of shipment and NDR IDs. An operation references the pair of shipment and conversation IDs. A timeline event with an operation must supply its matching conversation and shipment. Messages inherit the tenant through their conversation.

These composite foreign keys require extra unique indexes on the referenced columns. They prevent mixing valid IDs from unrelated records. All foreign keys restrict deletion of referenced parents. History is protected from cascading deletion, but the schema does not prohibit direct deletion by a privileged role.

The schema enforces reference consistency. Authentication, tenant-filtered reads and write authorization remain application responsibilities. There is no row-level security policy yet.

## State and retries

SQLAlchemy version checks detect stale ORM updates. Bulk SQL must check the version separately. Allocate message sequences under a conversation lock or retry a sequence conflict.

A unique pair of conversation ID and confirmation ID prevents processing the same decision twice. A later confirmation can authorize another operation. Store a globally unique idempotency UUID once and reuse it on every TMS retry. A PostgreSQL trigger rejects changes to the original identity, action, protected payload and key. Status and attempt count can change.

The recovery worker calls the durable service. Remote deduplication still depends on the TMS honoring the original key.

Human takeover sets the owner to human and records handoff time. The partial reminder index covers outstanding reminders on unresolved, agent-owned conversations. STOP suppresses contact immediately even while TMS synchronization is pending.

PostgreSQL stores timezone-aware instants. The ORM rejects naive timestamps and returns UTC. Future delivery-slot rules use Asia/Kolkata. First contact, first reply, closure and delivery are distinct events. Count a rescue only after delivery verification. Usage fields support future cost reporting. Evaluation should use a separate tenant and keep gold labels outside decision logic.

## Privacy boundary

- Fernet binds credential ciphertext to the tenant code. `IdentityService.for_conversation` joins the conversation through its shipment to the tenant, checks expiry, decrypts and recomputes the HMAC. Recovery additionally checks the expected tenant. A conversation ID alone does not authenticate an external caller. Retention defaults to 24 hours from intake. Reads fail after expiry and subsequent intake or worker maintenance removes expired ciphertext.
- Keep the identity HMAC key separate from the payload key. A change requires a migration plan for both tenant and suppression records.
- Fernet protects pending and confirmed payloads. The encrypted context binds tenant, shipment, AWB, conversation, confirmation and action. Confirmed snapshots also bind the idempotency key. Keep `PAYLOAD_ENCRYPTION_KEY` stable across restarts and separate from the database. Missing or invalid keys block protected persistence. See [secure setup](README.md#phase-5b-write-back-setup). Key rotation and retention policies are future work.
- Store masked messages and templated summaries only. Token counts, operation errors and timeline metadata have dedicated fields. Do not copy raw messages, courier remarks, phone numbers, full addresses or TMS payloads into text, metadata, logs or prompts.
- `privacy.extract_address` returns local secret-wrapped candidates from labeled text. It cannot reliably parse arbitrary multilingual addresses. Validate and confirm separately. `redact` emits category markers or withheld text for display, a constant timeline summary and only allowlisted canonical tokens for possible future model input. Unknown text has no model representation. Neither helper calls AI. Never serialize extracted values into unprotected fields. Treat AWBs and external IDs as restricted operational data.
