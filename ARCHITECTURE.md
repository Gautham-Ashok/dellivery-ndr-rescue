# Dellivery NDR Rescue architecture

## Phase 5A boundary

FastAPI serves liveness, readiness and API documentation. Readiness checks PostgreSQL with synchronous SQLAlchemy and psycopg in a worker thread. Each application instance owns a lazy connection pool. Sessions are short lived. Callers explicitly commit writes, failures roll back and shutdown releases the pool.

Alembic revision `ad50850ad985` creates nine domain tables. The only live application query is the readiness probe. The offline pilot analysis reads local files and writes aggregate Markdown. It never imports customer records into PostgreSQL.

Intake, customer chat, the conversation engine, TMS writes, scheduling, human controls, evaluation endpoints and reporting are planned. The database can represent their state today.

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

Phase 5B must use a separate write policy. Persist confirmation and the
idempotency key before a write, reuse the key on safe retries and reconcile
uncertain results. The current GET retry loop cannot send POST requests.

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

The conversation version enables SQLAlchemy optimistic concurrency on ORM flush. A stale update raises a conflict. Bulk SQL must check the version separately. Future confirmation handling should verify the pending ID, state, owner and authorized action, then update the conversation and insert the operation in one transaction. Allocate message sequences under a conversation lock or retry a sequence conflict. Order messages by sequence even when timestamps tie.

A unique pair of conversation ID and confirmation ID prevents processing the same decision twice. A later confirmation can authorize another operation. Store a globally unique idempotency UUID once and reuse it on every TMS retry. A PostgreSQL trigger rejects changes to the original identity, action, protected payload and key. Status and attempt count can change.

The future worker should claim a pending operation before sending it. A lost response may mean the TMS already acted. Mark the operation `pending_reconciliation` and reconcile before retrying with the original key. Local uniqueness alone cannot guarantee remote execution exactly once.

Human takeover will set the owner to human and record handoff time. The partial reminder index covers outstanding reminders on unresolved, agent-owned conversations. Workers must recheck ownership, STOP, customer replies, due time and sent time under concurrency control before sending one reminder. Escalation timing still needs agreement. STOP must suppress contact immediately even while TMS synchronization is pending.

PostgreSQL stores timezone-aware instants. The ORM rejects naive timestamps and returns UTC. Future delivery-slot rules use Asia/Kolkata. First contact, first reply, closure and delivery are distinct events. Count a rescue only after delivery verification. Usage fields support future cost reporting. Evaluation should use a separate tenant and keep gold labels outside decision logic.

## Privacy boundary

- Never persist TMS API keys in tenant rows. Future server-side authorization will resolve an opaque tenant code to credentials in a managed secret store.
- Before accepting real opt-outs, use a vetted keyed fingerprint service with a protected, tenant-scoped secret and normalized identity. Use the same service for outreach checks. The database validates 32 bytes and uniqueness only. A bare phone hash is unacceptable.
- Reserve `pending_payload_ciphertext` and `confirmed_payload_ciphertext` for authenticated, encrypted structured snapshots. Future code must use managed keys, access controls, versioned envelopes and retention rules. Leave these fields empty until protection exists.
- Store masked messages and templated summaries only. Token counts, operation errors and timeline metadata have dedicated fields. Do not copy raw messages, courier remarks, phone numbers, full addresses or TMS payloads into text, metadata, logs or prompts.
- Encryption, fingerprint generation and redaction are not implemented. Column types cannot verify those protections. Do not ingest real customer data in this phase. Treat AWBs, city and external identifiers as restricted operational data.
