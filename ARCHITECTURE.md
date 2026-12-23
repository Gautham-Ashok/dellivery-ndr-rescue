# Dellivery NDR Rescue architecture

## Phase 5B boundary

FastAPI serves liveness, readiness and API documentation. Readiness checks PostgreSQL with synchronous SQLAlchemy and psycopg in a worker thread. Each application instance owns a lazy connection pool. Sessions are short lived. Callers explicitly commit writes, failures roll back and shutdown releases the pool.

Alembic revision `ad50850ad985` creates nine domain tables. Readiness is the only FastAPI route that queries PostgreSQL. The offline pilot analysis reads local files and writes aggregate Markdown. It never imports customer records into PostgreSQL.

Trusted services can now persist and execute TMS writes. No public write route, background worker, intake, chat, human controls or evaluation endpoints run.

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
selects the development key from Settings. A future trusted evaluator adapter
must pass its own server-side key explicitly, including when absent. Explicit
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

A shipment may arrive before its brand has a configuration. The future application will look up policy by tenant and brand. Tenant codes and brand names must be canonicalized at intake. The schema enforces reference consistency. Authentication, tenant-filtered reads and write authorization remain application responsibilities. There is no row-level security policy yet.

## State and retries

SQLAlchemy version checks detect stale ORM updates. Bulk SQL must check the version separately. Allocate message sequences under a conversation lock or retry a sequence conflict.

A unique pair of conversation ID and confirmation ID prevents processing the same decision twice. A later confirmation can authorize another operation. Store a globally unique idempotency UUID once and reuse it on every TMS retry. A PostgreSQL trigger rejects changes to the original identity, action, protected payload and key. Status and attempt count can change.

A future worker must call the durable service. Local uniqueness alone cannot guarantee remote execution exactly once.

Human takeover will set the owner to human and record handoff time. The partial reminder index covers outstanding reminders on unresolved, agent-owned conversations. Workers must recheck ownership, STOP, customer replies, due time and sent time under concurrency control before sending one reminder. Escalation timing still needs agreement. STOP must suppress contact immediately even while TMS synchronization is pending.

PostgreSQL stores timezone-aware instants. The ORM rejects naive timestamps and returns UTC. Future delivery-slot rules use Asia/Kolkata. First contact, first reply, closure and delivery are distinct events. Count a rescue only after delivery verification. Usage fields support future cost reporting. Evaluation should use a separate tenant and keep gold labels outside decision logic.

## Privacy boundary

- Never persist TMS API keys in tenant rows. Future server-side authorization will resolve an opaque tenant code to credentials in a managed secret store.
- Before accepting real opt-outs, use a vetted keyed fingerprint service with a protected, tenant-scoped secret and normalized identity. Use the same service for outreach checks. The database validates 32 bytes and uniqueness only. A bare phone hash is unacceptable.
- Fernet protects pending and confirmed payloads. The encrypted context binds tenant, shipment, AWB, conversation, confirmation and action. Confirmed snapshots also bind the idempotency key. Keep `PAYLOAD_ENCRYPTION_KEY` stable across restarts and separate from the database. Missing or invalid keys block protected persistence. See [secure setup](README.md#phase-5b-write-back-setup). Key rotation and retention policies are future work.
- Store masked messages and templated summaries only. Token counts, operation errors and timeline metadata have dedicated fields. Do not copy raw messages, courier remarks, phone numbers, full addresses or TMS payloads into text, metadata, logs or prompts.
- Fingerprint generation and redaction remain pending. Do not ingest real customer data in this phase. Treat AWBs, city and external identifiers as restricted operational data.
