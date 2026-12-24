# RescueDesk · Dellivery NDR Rescue

[Start a customer demo](https://rescuedesk-ndr.onrender.com/) ·
[Open operations](https://rescuedesk-ndr.onrender.com/ops) ·
[Requirements matrix](docs/requirements_matrix.md) ·
[Verification evidence](docs/live_verification.md)

Choose a fictional failed delivery and language, then start a chat. In a
second tab of the same browser, select **Open demo workspace** in operations.
No operator password is needed. Use fictional information only. Confirmation
can change a real sandbox shipment. STOP takes effect immediately.

Render Free can take time to wake. The owner confirmed `OPENAI_ENABLED=false`.
The deployed chat uses deterministic multilingual interpretation. The
optional model was evaluated separately. FastAPI serves the React build,
loads tenant-scoped state from Neon and sends confirmed changes through
durable TMS operations. See [Architecture](ARCHITECTURE.md).

Dellivery NDR Rescue is a solo Forward Deployed Engineer competition project
for recovering failed deliveries through multilingual customer conversations.

## Problem

A non-delivery report (NDR) records a failed delivery attempt. Operations
teams still need to learn what the customer wants, confirm the next step
and record it in the transport management system (TMS). A customer reply
can be ambiguous, especially across languages. Acting on a misunderstood
reply could change a shipment without the customer's consent.

## Recovery workflow

1. Receive an NDR from the TMS and open a recovery case.
2. Use a WhatsApp-style web chat to ask the customer how to proceed in
   their preferred language. Keep personal information out of model prompts and logs.
3. Ask for explicit confirmation before changing a shipment. Honor STOP
   immediately and route unresolved cases to a person.
4. Apply deterministic rules to confirmed outcomes and update the TMS.
   Retrying a write should never apply the same change twice.
5. Show case progress and handoffs on an operations dashboard.

## Current status

**Phase 11B** targets [Render Free with Neon](docs/deployment_render.md).
Use the root [Blueprint](render.yaml) or the manual dashboard instructions.
The [Railway deployment](docs/deployment.md) remains an alternative.
Public routing and readiness passed. Successful public evaluator write-backs
remain unverified. See the [hybrid review](docs/evaluation_review.md).

Render probes `/health` without waking Neon. Check `/health/ready` manually.
The Free profile scans for reminders and recovery after the first minute
and every six minutes after each cycle. Work can resume from Neon after
sleep, but reminder, handoff and recovery deadlines cannot be guaranteed.
Review pending operations before enabling recovery. No deployment runs a
database migration automatically on application startup.

**Phase 8 adds RescueDesk**, a mobile and desktop customer chat for five
sandbox delivery scenarios. Customers can use English, Hinglish, Hindi or
Tamil. **Phase 9 adds the operations console** with case search, handoff,
review, analytics and brand policy controls.

**Phase 6B.2 adds optional, privacy-gated intent interpretation. It defaults to off.**
The [G1 baseline](docs/evaluation_baseline.md) records 82.00% action accuracy
and 63.67% strict outcome accuracy. The engine was held fixed for this evaluation.
The synchronous client supports reattempts, address changes, prepaid link
requests, returns and opt-outs. The service is callable by trusted backend
code. Evaluation, polling, recovery and reminders are disabled by default.
The evaluation endpoints retain their contracts and work without OpenAI.

Phase 4B added nine domain tables and the initial Alembic migration.
Revision `ad50850ad985` was applied to Neon and verified against the SQLAlchemy
models. See [Architecture](ARCHITECTURE.md) for the relationships, retry
design and privacy boundaries. Do not load real customer data until the
required protections are implemented.

Phase 4A established PostgreSQL readiness and session handling. Both direct
psycopg and SQLAlchemy executed `SELECT 1` successfully, and
`GET /health/ready` returned HTTP 200.

FastAPI retains its liveness check, restricted CORS and API
documentation. It starts without database, TMS or OpenAI
credentials. Read the
[M1 discovery note](docs/discovery.md) for the problem, scope, risks and proposed
measurements. The [pilot analysis](docs/pilot_analysis.md) contains aggregate
counts from the supplied files.

## Technology stack

| Area | Technology | Status |
| --- | --- | --- |
| Runtime | Python 3.12 | Local environment verified |
| API | FastAPI, Uvicorn and Pydantic Settings | Customer chat, health, documentation and opt-in evaluation endpoints |
| Storage | PostgreSQL, synchronous SQLAlchemy 2, psycopg 3, Alembic | Nine domain tables migrated and verified |
| Web interface | React 19, Vite 8, TypeScript, Tailwind CSS 4 | RescueDesk customer demo and chat |
| Integrations | HTTPX, Fernet and OpenAI Python SDK | TMS reads and synthetic writes verified. Latest controlled live AI check passed all five routes |
| Tests | unittest, pytest and HTTPX via TestClient | Offline suite and opt-in PostgreSQL integration tests |

## Run RescueDesk locally

Use the backend environment described below. Configure `DATABASE_URL`,
`TMS_API_KEY`, `IDENTITY_HMAC_KEY` and `PAYLOAD_ENCRYPTION_KEY` on the server.
Keep secrets out of frontend files. OpenAI is optional. Use one backend worker.
From the repository root in PowerShell, start the API in the first terminal.

```powershell
backend\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
backend\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

In a second terminal, also from the root, use the locked packages. Development
was checked with Node 26.15.1 and npm 11.21.3. Tailwind uses the
[official Vite plugin](https://tailwindcss.com/docs/installation/using-vite).

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Open [RescueDesk](http://localhost:5173). Vite proxies relative API requests
to FastAPI. Choose a scenario and language. **Start conversation** creates a
fictional TMS sandbox shipment. Only use fictional information. Try scheduling,
select a date and slot, then change or confirm the proposal. Confirming can
write to that sandbox shipment. STOP immediately suppresses contact.

Refresh resumes the current chat. The back arrow lets you resume or explicitly
start a new demo. A new demo replaces access to the previous conversation.
If creation is uncertain, wait two minutes and check the session before
starting another. The server never retries creation automatically.

### Build and browser checks

From `frontend`, with Chrome installed and port 8765 free, run

```powershell
npm.cmd run lint
npm.cmd run build
npm.cmd test
```

The build runs strict TypeScript checks. Playwright starts a temporary FastAPI
fixture serving the build with a temporary database, mock TMS and AI disabled.
Screenshots go to `frontend/test-results/`. Restart the regular FastAPI server
after building to use the single-origin app at [port 8000](http://127.0.0.1:8000).
Production requires HTTPS and `APP_ENV=production`. The public demo runs on Render.

### Operations console and judging

Use the public links above or the local servers below. The console shares the customer site's
origin. Keep the same hostname and browser profile for both tabs.

1. Open [Customer demo](http://localhost:5173/), select a scenario and start
   a fictional chat. Leave it open. No staff password is needed for judging.
2. Open [Operations console](http://localhost:5173/ops) in a second tab.
   Select **Open demo workspace**. Only this browser's unexpired demo cases
   for the configured sandbox tenant are eligible.
3. In **Conversations**, select the masked reference and **Take over**.
   Wait for Human support in the customer header. Type “Please help with my
   delivery” in customer chat. The assistant stays silent.
4. Switch back, choose a suggested operator reply and send it. Check delivery
   in the first tab. Select **Return to automation**, then try scheduling a
   delivery. Confirm only when you want a real sandbox write.
5. Inspect **Shipments** for the timeline. Try a second scenario and request
   support to populate **Review queue**. **Analytics** shows the current
   cohort. **Brand settings** controls greeting tone, languages, action
   permissions and initial reminder delay. Start a new chat of the same brand
   to check greeting changes. STOP always overrides ownership and policy.

For staff access, configure a separate high-entropy random `OPS_ACCESS_KEY`
of at least 32 characters through server-side secret management. Restart
FastAPI. Sign out of demo access, expand **Operator sign-in** and enter the
key privately. Leaving the setting blank disables staff login. Staff see only
the configured TMS tenant, excluding linked demo shipments. Use a dedicated
tenant for operations. Never share its access key with judges.

This pilot uses a shared operator role. Add named identities, revocation,
login throttling and retention controls before use with real customer data. Human
messages use approved multilingual phrases or limited English delivery
vocabulary. Sensitive or unfamiliar customer text can appear as private.
Use the suggested replies if a draft is rejected.

Dates select failed attempts in IST. The rescue rate divides distinct
contacted shipments with verified corrective writes by distinct contacted
shipments. It measures provisional recovery. Delivery verification is a
separate outcome. See [metric definitions](ARCHITECTURE.md#operations-console).

### Pilot boundaries

Access uses an HttpOnly cookie and a two-hour demo window. History shows
masked customer text after refresh. Replies from a human require an operator
to actually send them. Reminder and recovery workers remain opt-in. Payment
links are disabled unless a trusted exact `PAYMENT_LINK_HOST` is configured
and a verified pending prepaid shipment returns an HTTPS link on that host.
Never enter payment details in the demo. See [architecture](ARCHITECTURE.md)
for limits and the session security model.

## Local setup on Windows

From the repository root, create the environment once and check its interpreter.

```powershell
py -3.12 -m venv backend/.venv
backend\.venv\Scripts\python.exe --version
```

If the launcher cannot find Python, check `python --version`. If it reports
3.12.x, use `python -m venv backend/.venv` instead. Skip environment creation
when `backend/.venv` already exists.

## Run the backend on Windows

Use PowerShell from the repository root. The development requirements include
the runtime packages and test tools. For a runtime-only install, use
`backend/requirements.txt` instead of `backend/requirements-dev.txt`.

```powershell
backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
backend\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

The API reads the repository root `.env` if present. Use `.env.example` as a
template only when you need a new private file. Process variables take
precedence. Blank optional settings fall back to defaults. Evaluation is off
by default. Set `FRONTEND_URL` to a single browser origin without a path.
Access logging is disabled to keep client addresses and query strings out of logs.

- [Health](http://127.0.0.1:8000/health) reports that the API can respond.
  It does not check PostgreSQL, TMS or OpenAI.
- [Readiness](http://127.0.0.1:8000/health/ready) runs a read-only PostgreSQL
  probe. A 200 means the query succeeded. Missing settings, authentication
  failures and database outages produce the same 503 response.
- [Swagger UI](http://127.0.0.1:8000/docs) and [ReDoc](http://127.0.0.1:8000/redoc)
  display the [OpenAPI schema](http://127.0.0.1:8000/openapi.json).

In a second PowerShell window, check the running service and run offline tests
from the repository root. These tests use an in-memory API and temporary
analysis fixtures, so they can also run with the server stopped.

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8000/health
backend\.venv\Scripts\python.exe -m pytest backend/tests -q --ignore=backend/tests/integration
```

Press Ctrl+C in the server window to stop Uvicorn. The pinned Starlette
version warns that TestClient support for HTTPX is deprecated. Recheck
transport compatibility before upgrading.

## Read-only TMS verification on Windows

Run from the repository root after installing the development requirements.
The [official sandbox documentation](https://d2fx6o52qv8n2b.cloudfront.net/)
describes the GET endpoints. Keep `TMS_API_KEY` in the private root `.env`
or process environment. Leave `TMS_BASE_URL` at the official HTTPS origin.
The client sends Bearer authentication and refuses redirects. The key is
optional for FastAPI startup and health checks.

Run just the synthetic tests without contacting the sandbox.

```powershell
backend\.venv\Scripts\python.exe -m pytest backend/tests/test_tms.py -q
```

Opt in to the live check only when the key is available.

```powershell
backend\.venv\Scripts\python.exe -m scripts.verify_tms --live
```

The script samples up to two typed pages, following `next_page`. It checks
consistent totals, page sizes, distinct NDR IDs and continuation pointers,
then verifies an AWB lookup, shipment timeline and two pincodes. It needs at
least one event. It prints aggregate results and never changes shipments.

The synchronous client follows `next_page` until null and detects loops.
It validates six ASCII digits locally and requires both `valid` and
`serviceable` for delivery. Use a synchronous route or worker thread for
future calls. Supply evaluator credentials explicitly with
`TMSClient(api_key=...)`. Only omission selects the development key.

Use **one application worker** for this pilot. Each process enforces its own
rolling limit of 30 attempts per minute per key. Avoid simultaneous scripts
using the same key. Each GET allows five attempts within a 90-second retry
budget, with exponential backoff, jitter and server-directed delays.
See [TMS architecture](ARCHITECTURE.md#read-only-tms-client) for failure
categories and privacy boundaries. The fixed 2,000 events belong to the
offline pilot dataset. Synthetic NDRs change the live sandbox total.

## Phase 6B.2 optional intent interpretation

The local engine handles clear requests, STOP, confirmations, human ownership,
address collection and commercial policy. If enabled, the optional interpreter
can suggest a delivery time, prepaid proposal or human handoff for an unclear
turn. It can also abstain. It cannot confirm a change, write to the TMS, return
an order, issue a payment link or generate a reply. Customer replies still use
the four local template sets.

Only reviewed category labels may leave the backend. A short multilingual
glossary preserves word order and concepts such as timing and payment. An
unknown word or privacy flag blocks external processing. This limits coverage
of unfamiliar vocabulary. No free text, chat history or customer identifiers
are included. See [routing and accounting](ARCHITECTURE.md#optional-interpretation).

Install the pinned backend requirements and apply Alembic through
`6b2f103acf81` before enabling. This adds one anonymous usage table alongside
the nine domain tables. Configure the key privately as `OPENAI_API_KEY`.
Keep `OPENAI_ENABLED=false` for offline work. To opt in for a server session,
set `$env:OPENAI_ENABLED = "true"` in PowerShell before starting the server.
Set it to `"false"` and restart to disable. Startup makes no model request.

The pilot allows only `OPENAI_MODEL=gpt-4.1-mini`, a small multilingual model
supporting [structured responses](https://developers.openai.com/api/docs/guides/structured-outputs).
The [standard token prices](https://developers.openai.com/api/docs/models/gpt-4.1-mini)
used for estimates are $0.40 input and $1.60 output per million tokens.
Set `OPENAI_INPUT_USD_PER_MILLION` and `OPENAI_OUTPUT_USD_PER_MILLION` if prices
change. `OPENAI_INR_PER_USD=85` is a configurable planning assumption.
`OPENAI_MAX_DAILY_COST_USD=0.50` and `OPENAI_MAX_TOTAL_COST_USD=3.00` are
shared UTC-day and lifetime pilot ceilings. They may be lowered. These are
application estimates, separate from provider billing and any other API use.

### Offline challenge

From the repository root run

```powershell
backend\.venv\Scripts\python.exe -m evals.challenge
backend\.venv\Scripts\python.exe -m pytest backend/tests/test_openai.py -q
```

The fixed [synthetic cases](evals/challenge_cases.py) have separate
[expected outcomes](evals/challenge.py). Before routing changes the engine
matched **29/60**. English and Hinglish each matched 6/15, Hindi 8/15 and
Tamil 9/15. The disabled engine produced the same counts afterward. This
exercise includes indirect scheduling, corrections, disputes, mixed requests,
commercial pressure, opt-outs, sensitive input and injection attempts.
It compares mock writes, outcomes and follow-up categories. It is a developer
challenge with its own rubric, separate from the official replay and external
validation. The live five-case check below did not evaluate this challenge set.

### Phase 10B — paired synthetic evaluation

The [saved offline replay](evals/results/challenge_deterministic.json) reproduced
**29/60 routes (48.33%)** across 84 customer turns. English and Hinglish each
matched 6/15, Hindi 8/15 and Tamil 9/15. The separate strict write check passed
9/24, including two verified provisional rescues. It recorded zero incorrect
modifications, duplicate bookings, unauthorized promises or evaluation errors.
The original parser missed an English communication opt-out. The developer's
[live hybrid pass](docs/evaluation_hybrid.md) reached 35/60 and missed the
same STOP. It also recorded one incorrect modification. Leave AI disabled.

**Phase 10C** recognizes more channel-specific stop commands, indirect dates,
meal-relative slots, digital payment requests, ownership disputes, fee waivers
and requests for staff. Corrections invalidate old proposals. A conflicting
model suggestion leads to clarification. Landmark and postal labels stay local.
Address completion still requires serviceability and confirmation.

The [new offline results](evals/results/challenge_10c.json) matched 60/60
final routes, 15/15 per language, 24/24 strict write targets and 12/12 bookings.
All four STOP cases passed. No incorrect modifications, duplicates or promises
were recorded. The [supplied replay](docs/evaluation_deterministic_10c.md)
retained 300/300 strict outcomes. These are regression results on analyzed
examples. The revised hybrid path has only been tested with mocks.

From the repository root, either of these PowerShell commands runs offline.
The first is the unchanged original scorer. The second also verifies both
frozen source hashes and computes supplemental diagnostics.

```powershell
backend\.venv\Scripts\python.exe -m evals.challenge
backend\.venv\Scripts\python.exe -m evals.hybrid
```

The fixed input SHA-256 is
`d4e0d6bc48837e1d48732e8656c3a805160b5addba641f6bab60eee86f266b0a`
after LF normalization. The runner checks the separate scoring source too.
Both arms use the same scenarios, 5 January 2026 reference clock in IST,
stateful HTTPX mock and a fresh in-memory database per case. The runner
observes routing in a standalone sequential process. Keep it separate from
the web server. Expected outcomes are used only for scoring.

**Paid opt-in** — run the following command only after review, with the
server's OpenAI key, supported model and migrated PostgreSQL AI ledger
configured. This enables the adapter only in the evaluation process.

```powershell
backend\.venv\Scripts\python.exe -m evals.hybrid --live
```

Each invocation permits at most 60 requests and **USD 0.10 estimated spend**.
Before each request the runner checks its remaining allowance using the
application's conservative 8,192-token input reserve and bounded output.
The persistent daily and pilot limits also apply. Known usage releases
unused reservation amounts. Unknown usage retains the entire reservation.
Do not restart an interrupted run without checking the ledger. The command
refuses to overwrite existing hybrid reports. Archive both before a repeat.

With reported provider usage, the command creates `docs/evaluation_hybrid.md`
and `evals/results/hybrid.json`. A partial run exits nonzero and includes
fallback outcomes. No reported usage means no live report. Compare paired
gains and regressions, strict corrective outcomes and safety flags before
interpreting the net route change. The invocation rate uses customer turns.
The disabled pass makes no requests. Its privacy counts identify inputs
without approved cues, including vocabulary gaps. They cannot establish
whether a model would have helped.

The challenge labels final routes. Supplemental intent matches and macro F1
use outcome-derived proxies only where a category is identifiable. Date and
slot checks require the committed booking fields. Model-only estimates use
reported input and output tokens, configured prices and INR exchange rate.
`evals.hybrid_metrics.economics` accepts same-period INR estimates for hosting,
database, messaging, AI and human handling. Missing inputs leave the total
unavailable. No verified delivery or financial savings follow from a booking.
The synthetic exercise and the previously studied 300 development cases
cannot establish accuracy on unseen customer conversations.

Frozen input SHA-256 after normalizing CRLF to LF
`d4e0d6bc48837e1d48732e8656c3a805160b5addba641f6bab60eee86f266b0a`.

### Optional paid verification

**Third live run — PASS.** The developer ran the same five synthetic scenarios
against live OpenAI with a mock TMS. All five requests reserved budget, all five
interpretations were accepted and all five routes matched. English and Hindi
rescheduling, Hinglish and Tamil prepaid proposals, and English human assistance
passed. Usage was available for every request.

| Run | Accepted | Routes matched | Input tokens | Output tokens | Estimated USD | Result |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 2/5 | 2/5 | 1,313 | 149 | $0.0007636 | FAIL |
| 2 | 3/5 | 3/5 | 1,499 | 152 | $0.0008428 | FAIL |
| 3 | 5/5 | 5/5 | 1,931 | 155 | $0.0010204 | PASS |

These repeated checks verify routing on five known cases. They cannot establish
accuracy on unfamiliar requests. The separate 60-case comparison is above.

**First live run — failed the five-route acceptance check.** The developer
ran five fictional cases. Each passed the privacy gate and reserved budget
once. The anonymous ledger matched the reported totals of 1,313 input and
149 output tokens, zero unknown usage and **$0.0007636 estimated cost**.
All five responses parsed. Two passed interpretation checks and two reached
the expected route. Three recorded `clarify`, zero recorded `failed`.
The original script required both counts to reach five. An accepted proposal
was never a shipment confirmation.

The old ledger cannot identify the three cases or distinguish model uncertainty
from local rejection. The glossary removes linguistic nuance, but all five
requests reached the model. Offline review found that an English politeness
word overrode Hinglish context. There is no evidence linking that bug to a
specific live result. The revised parser recognizes the Hinglish postposition
and the verifier now checks language, pending proposal details and handoff
state. It reports separate clarification reasons and an explicit pass or fail.

**Second live run — failed the five-route acceptance check.** The developer
reported five reservations, three accepted interpretations and three verified
routes. The run used 1,499 input and 152 output tokens at an estimated
$0.0008428. Both remaining responses had a valid structured intent of
`unknown` with neither conflict nor clarification flagged. The aggregate
report cannot identify which scenarios abstained or why.

Offline reconstruction showed that all five inputs carried the local parser's
`unknown` trigger. The old glossary dropped payment-method links and mapped
support and staff to the same label. The new representation keeps the trigger
local, signals corrections separately and retains more grammatical relationships
within the same closed vocabulary. The instructions use generic examples to
distinguish identifying a requested service from authorizing a change. They
allow missing details and require clarification when intent is uncertain.
The runs cannot isolate the contribution of each change.

Only after reviewing the integration, run the following from the repository root.

```powershell
backend\.venv\Scripts\python.exe -m scripts.verify_openai --live
```

This explicitly enables AI for the verifier process. It uses five fictional
turns, SQLite chat storage and a mock TMS. The shared PostgreSQL ledger
persists usage. Each run permits at most five requests and $0.02 in combined
reservations within the remaining pilot budget. Per scenario it prints the
expected and validated returned intent and language, decision, clarification
reason and route match. Invalid responses show unavailable fields. It also
prints aggregate token and cost estimates. All five must pass without any
shipment writes. A nonzero exit indicates incomplete
verification. Avoid repeated runs without checking remaining budget.

## Phase 6B.1 deterministic replay

The [repeat evaluation](docs/evaluation_deterministic_v2.md) and
[aggregate JSON](evals/results/deterministic_v2.json) cover all 300 previously
analyzed conversations. These results measure regression on known inputs.
The examples reuse wording and cannot establish generalization to new customers.

| Measure | Frozen baseline | Deterministic v2 |
| --- | ---: | ---: |
| Action accuracy | 246/300 (82.00%) | 300/300 (100%) |
| Strict outcome accuracy | 191/300 (63.67%) | 300/300 (100%) |
| Macro F1 | 79.07% | 100% |
| Incorrect modifications | 55 | 0 |
| Missed STOP | 1 | 0 |
| Duplicate effects / detected promises | 0 / 0 | 0 / 0 |
| Unresolved classifications | 54 | 0 |
| Correct provisional rescues | 122 | 183 |

Local comparison of fields and intent sequences identified the following causes.

- All 55 address lines included extra words. Introductions survived segmentation.
  Landmark postpositions remained in 26 values, and six city fields were wrong.
  The parser now handles introductions, prefix and suffix landmarks and PIN labels
  separately. It retains valid parts across PIN corrections and asks about
  conflicting fields. A missing city can still use the shipment city unless
  the customer signals a move. Unlabeled locality and city boundaries remain ambiguous.
- One mixed-language STOP fell through to delivery handling. Unicode normalization
  and communication cues now run before normal replies, including during takeover.
  STOP remains silent. Negated commands and stopping a delivery have separate tests.
- A dispute obscured an explicit return request in 15 cases. Broad negation
  blocked four more returns and three online payment requests. Three Tamil
  payment questions used an inflection the previous rule missed. A dispute
  alone still needs clarification. Lack of cash alone gives no authorization.
- Sixteen hostile turns lacked a recognized insult. Eleven unrelated questions
  were routed toward delivery and one was unknown. Topic checks now precede
  calendar parsing. Ordinary complaints and partial delivery questions have
  separate regression tests.

All changes still use encrypted drafts, current confirmation and durable writes.
STOP is the sole confirmation exception. No address or customer turn goes to a
model. The supplemental written notes score 248/300, including conflicts over
STOP acknowledgment and additional offers on closure or commercial requests.
The 35 redirects and policy responses remain open for delivery help. A successful
mock write does not establish delivery or authoritative PIN coverage.

Next, evaluate independent paraphrases and ambiguous mixed intents. An optional
model could propose an intent from privacy-approved tokens or abstain for human
review. Keep address handling, suppression, validation, confirmation and execution
local and deterministic.

## Phase 10A offline benchmark

Use Python 3.12 with the backend requirements installed. Point `PILOT_DATA_DIR`
in the process environment or ignored root `.env` to the original directory
containing `sample_conversations.jsonl` and `ndr_events.jsonl`. From the repository
root in PowerShell run

```powershell
backend\.venv\Scripts\python.exe -m evals.runner --name deterministic_v2
```

The runner defaults to `deterministic_v2`. Use a new ASCII identifier to keep
a separate run. The original [Markdown report](docs/evaluation_baseline.md) and
[aggregate JSON](evals/results/baseline.json) are frozen. The CLI reserves
`baseline`. No server, API credentials,
external AI, PostgreSQL or live sandbox access is needed. The runner checks
the official counts and distributions and exits nonzero on validation or
execution errors. A low score alone does not cause an error exit.

Each record receives its own in-memory SQLite database and stateful mock
TMS. The real orchestrator handles the original turns in order. The scorer
sees gold only after replay. The clock starts Monday 5 January 2026 at
10:00 IST. Silent cases advance through reminder, handoff and an extra check.
The mock accepts six-digit PINs starting with a two-digit prefix seen in the
separate NDR file. This does not establish actual courier serviceability.

Action accuracy checks the observed class. Strict accuracy checks the required
fields, confirmed operation, remote effect and applicable safety behavior.
All rows count. The report also shows the impact of additional written behavior
notes, including a STOP acknowledgment that conflicts with immediate silence.
The provisional rescues cover reschedules, corrected addresses and
prepaid transitions. Zero model spend excludes infrastructure and human costs.
Actual delivery remains unverified. Compare JSON results excluding
`variable_timing_ms` for reproducibility.

Run synthetic harness tests separately with
`backend\.venv\Scripts\python.exe -m pytest backend/tests/test_baseline.py -q`.
The Phase 7 verifier below uses real HTTP and changes the sandbox. It is
independent of this offline benchmark.

## Phase 7 competition evaluation

Use a migrated database and stable `IDENTITY_HMAC_KEY` and
`PAYLOAD_ENCRYPTION_KEY`. The start request supplies its own TMS key.
Both routes are absent from routing and Swagger when `EVAL_ENABLED=false`.
For local testing, use a dedicated PowerShell session at the repository root.

```powershell
$env:EVAL_ENABLED = "true"
backend\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log
```

Visit [Swagger](http://127.0.0.1:8000/docs). After Ctrl+C, use
`Remove-Item Env:EVAL_ENABLED` in that shell to clear the override.
No login, cookies or additional authorization headers are required.
Treat the returned ID like a secret. Anyone with it can send messages.
Use HTTPS for deployment and redact URL paths, request bodies and response
bodies from proxy and monitoring logs. Enable only during evaluation.

### Exact HTTP contracts

These examples are fictional. The start credential and ID below are placeholders.

**POST `/api/eval/conversations`**

```json
{"awb":"fiction","tms_api_key":"synthetic-key"}
```

HTTP 200 for a new English conversation

```json
{"conversation_id":"<private-id>","messages":[{"text":"Demo · We missed you. When can we try delivery again?"}]}
```

**POST `/api/eval/conversations/{id}/messages`**

Replace `{id}` with the entire returned string, including the signature.
Send just the current turn. This example assumes 1 January 2026 in India.

```json
{"text":"Tomorrow evening"}
```

HTTP 200

```json
{"messages":[{"text":"Deliver on 2026-01-02 (evening)? Please confirm."}]}
```

An explicit confirmation goes to the same message URL. The handler waits
for durable processing before reporting success. Replayed confirmations,
STOP and human-owned turns can return `{"messages":[]}`. A repeated start
returns the existing ID without a second greeting. When suppression prevents
creation, HTTP 409 avoids inventing a conversation. See the
[error and security rules](ARCHITECTURE.md#evaluation-api).

### Verification

```powershell
backend\.venv\Scripts\python.exe -m pytest backend/tests/test_eval.py -q
backend\.venv\Scripts\python.exe -m scripts.verify_eval --live
```

The first command uses synthetic HTTPX responses. The second **writes to
the real sandbox** using the configured `TMS_API_KEY` and requires Neon
schema creation permission. Stop other clients using that key first. Each
run creates a fresh verification schema and requests two fictional NDRs.
It checks a Hindi booking, replay and a separate STOP through temporary
loopback Uvicorn. It never retries NDR creation. On incomplete runs inspect
the aggregate result before creating more test cases. The schema and
sandbox fixtures remain for audit. The script clears the verification
tenant's encrypted credential copy on normal cleanup.

Local HTTP verification passed. On Render both routes rejected empty bodies
with a sanitized 422. To exercise successful calls, first confirm ownership
of the deployed domain, AI disabled on both sides and permission to write
fictional shipments. Pause other testing on this key.

```powershell
backend\.venv\Scripts\python.exe -m scripts.verify_production --live-synthetic-writes
```

This opt-in check uses the local sandbox credential at the fixed public
origin. It requests 12 fictional NDRs with a 61-second gap between cases.
The retained cases can affect tenant metrics. Use a dedicated test key.
Never rerun blindly after an incomplete creation. Payment-link verification
also needs an independently trusted local PAYMENT_LINK_HOST. See the
[test matrix](docs/live_verification.md) for the precise scope.

## Phase 6A conversations

Run these commands in PowerShell at the repository root. The demo uses a
fixed clock, fictional customers, HTTPX MockTransport and temporary SQLite.

```powershell
backend\.venv\Scripts\python.exe -X utf8 -m scripts.demo_conversations
backend\.venv\Scripts\python.exe -m pytest backend/tests/test_conversations.py -q
```

[Eight mock transcripts](docs/conversation_demo.md) show the conversation
results. The [state diagram](ARCHITECTURE.md#conversation-engine) explains
the transaction boundaries and safety checks.

Construct `Orchestrator(intake)` with the existing `IngestionService`.
Use `start_conversation(awb, tms_api_key)` and pass the returned conversation
ID to `handle_message(conversation_id, text)`. Both are synchronous trusted
service calls. Use a worker thread from asynchronous code. A caller must
authorize access before passing any conversation ID. A suppressed new case
can return a null ID and no messages. A repeated start never greets twice.

The parser supports English, Roman Hinglish, Hindi and Tamil. It recognizes
delivery, address, online payment, refusal, corrections, confirmation, STOP,
human requests and safety exceptions. It uses no model or translation API.
Each modification requires a current proposal and an explicit confirmation
except STOP. Address details stay encrypted. Only the last two PIN digits
appear in the customer prompt. No refunds, discounts or free shipping are
promised. A scheduled delivery or return is not proof of rescue.

Use `take_over(id)` and `return_to_agent(id)` to change ownership. Both
invalidate old proposals. Human-owned turns are masked and stored without
normal automated replies. STOP always takes priority.

Set `REMINDERS_ENABLED=true` only for an intentional pilot. The worker
checks every minute. The assumed defaults are 30 minutes to one reminder
and 60 more minutes to handoff. Override with `REMINDER_DELAY_MINUTES`
and `HANDOFF_DELAY_MINUTES`. A brand delay overrides the first interval.
These are engineering assumptions awaiting client agreement. Messages
are recorded in the local chat history. There is no WhatsApp transport
or delivery receipt. The initial timestamp measures local message creation.

Rule coverage is finite, especially for mixed languages, ambiguous dates
and unlabeled addresses. Phase 6B.2 adds an optional intent interpreter
behind the same safety, privacy and confirmation checks.

## Phase 5C intake and recovery

From the repository root, keep the existing payload encryption key. Set up
the separate identity key once if absent. The utility requires an ignored,
untracked local `.env` and refuses to replace a configured key. Close other
editors of the file first. Restart running processes after setup.

```powershell
backend\.venv\Scripts\python.exe -m scripts.setup_payload_key --generate-identity
Push-Location backend
.\.venv\Scripts\python.exe -m alembic upgrade head
Pop-Location
backend\.venv\Scripts\python.exe -m scripts.verify_ingestion --live
```

The verifier requires `DATABASE_URL`, `TMS_API_KEY`, `IDENTITY_HMAC_KEY`,
`PAYLOAD_ENCRYPTION_KEY` and schema creation permission. It reads one open
sandbox case twice, checks tenant ownership, record counts and sensitive
fields, then rolls back the isolated schema. It sends no messages or TMS writes.
The developer verified live intake before Phase 6A. The conversation demos
use only synthetic TMS responses.

Trusted synchronous code can use `IngestionService(database.session_factory(),
settings).ingest_by_awb(awb, tms_api_key)`. Only omission selects the development
key. The service checks both TMS records, stores the encrypted credential,
resolves the brand policy, checks STOP and initializes or returns the conversation.
No message or contact timestamp is created. Treat initial contact eligibility as
a hint. Recheck suppression, ownership and message state before any future send.

Keep both secrets stable and separate. Credentials expire 24 hours after
last validated intake by default (`CREDENTIAL_RETENTION_HOURS`, 1–720).
Expiry blocks retrieval immediately. Intake and background cycles clear
expired ciphertext. An idle deployment can retain inaccessible expired rows
until the next cycle. Do not rotate identity keys without migrating tenant and
STOP identities. See [architecture](ARCHITECTURE.md#intake-and-recovery).

For a **persistent** manual batch, use the command below only when authorized
to save sandbox records in the configured application schema.

```powershell
backend\.venv\Scripts\python.exe -m scripts.ingest_batch --live
```

Use a single Uvicorn worker. `POLLING_ENABLED` and `RECOVERY_ENABLED` default
to false. Polling uses only the development tenant. The default
`POLL_INTERVAL_SECONDS` is 300 and `POLL_BATCH_SIZE` is 5. Recovery can
**execute real confirmed writes** using stored credentials. Its defaults
are `RECOVERY_INTERVAL_SECONDS=60` and `RECOVERY_BATCH_SIZE=5`. Both batches
are limited to 20. Neither job sends chat messages.

## Phase 5B write-back setup

Install the updated development requirements first. Keep the same
`PAYLOAD_ENCRYPTION_KEY` across processes, deployments and restarts.
Use a managed secret store in deployments. Back it up securely. Replacing
or losing the key makes pending proposals and confirmed operations unreadable.
The API can start without the key, but protected persistence fails closed.

For a **new local key only**, run this explicitly from the repository root
with other editors of the ignored `.env` closed. The utility requires an
existing ignored, untracked file and refuses to replace a configured key.
It prints no secret. Restart any running server afterward.

```powershell
backend\.venv\Scripts\python.exe -m scripts.setup_payload_key --generate
```

Trusted backend code constructs `OperationService(database.new_session,
client, settings)`. Use a tenant with the client's opaque `tenant_code`.
Save the proposal, obtain explicit customer confirmation of the exact
action, call `confirm` and pass its committed UUID to `execute`. For STOP,
call `stop` with an already protected customer identity before attempting
remote synchronization. Check `suppressed` before any future outreach.
Read the [operation lifecycle](ARCHITECTURE.md#durable-write-lifecycle)
before enabling recovery.

Run the synthetic write tests without contacting the sandbox.

```powershell
backend\.venv\Scripts\python.exe -m pytest backend/tests/test_writes.py backend/tests/test_operations.py -q
```

The following **changes the sandbox**. Each invocation requests five fresh
fictional NDRs in the configured tenant. It accepts only matching creation
responses, uses separate shipments, never retries creation and never
selects a seeded shipment. It checks a same-key replay and counts matching
timeline events. A partial failure may leave synthetic records. Inspect the
aggregate result before deciding whether another run is appropriate.

```powershell
backend\.venv\Scripts\python.exe -m scripts.verify_tms_writes --live
```

This is direct client verification. It does not require an encryption key,
insert NDRs in PostgreSQL or run the durable service. The automated service
tests use temporary Fernet keys, a stateful fake TMS, an isolated SQLite
file for real commits and a PostgreSQL rollback test for schema compatibility.

### Combined Neon and TMS verification

With the configured database, sandbox and encryption secrets, the following
opt-in command **creates persistent synthetic records**. Run only when a new
test shipment and isolated schema are needed. It requires schema creation
permission. Never repeat a run blindly after a lost creation response.

```powershell
backend\.venv\Scripts\python.exe -m scripts.verify_durable --live
```

The combined check passed through `OperationService`. The encrypted proposal
and confirmed operation were read back in separate sessions before dispatch.
One write scheduled the requested IST date and slot. A new service instance
replayed the confirmation and execution with zero additional HTTP attempts.
Independent shipment reads showed one matching booking before and after replay.

One fictional sandbox NDR and its booking remain. The isolated Neon schema
(`ndr_verify_*`) retains one tenant, shipment, NDR, conversation and successful
operation, plus four sanitized timeline events. Keep these schemas and the
sandbox feed out of production reporting. No application tables were changed
by the combined check.

## PostgreSQL setup and checks on Windows

Use the installation and startup commands above from the repository root.
The only database setting is `DATABASE_URL`. For a new setup, copy the
direct PostgreSQL URI from your provider into that entry in the private
root `.env` using a local editor. Keep the provider's encoded characters
and TLS options intact. Never put the URI in shell history, Git or Alembic
configuration. Restart Uvicorn after changing local settings. No TMS or
OpenAI credentials are needed.

SQLAlchemy selects the synchronous psycopg driver using a parsed URL.
The first database request initializes one pool per application instance.
Each pool retains up to two connections and permits one additional connection
under load. Checkout waits up to five seconds. The default connection
timeout is five seconds. A positive provider timeout takes precedence.
The pool checks reused connections before handing them out.

Each request gets its own session. Writes must explicitly commit
their transaction. Exceptions trigger rollback and the session always closes.
Application shutdown releases the pool. No tables are created at startup.

In a second PowerShell window, check the running API. The readiness command
contacts the configured database. A 503 is expected without working credentials.

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8000/health
curl.exe -i http://127.0.0.1:8000/health/ready
```

Readiness checks only `SELECT 1`. It cannot confirm that tables exist or
that the database role can run migrations. If the check fails, privately
verify the active provider credentials, process overrides and network access.
Keep raw errors and connection information out of logs and issue reports.

Run the offline database tests from the repository root with the server stopped or
running. They use synthetic configuration and mocks, with no live database.

```powershell
backend\.venv\Scripts\python.exe -m pytest backend/tests/test_database.py backend/tests/test_models.py -q
```

For the full suite, use a migrated PostgreSQL database. The opt-in tests
insert synthetic rows inside a transaction, isolate each test with a savepoint
and roll back the outer transaction. They never delete or commit application
data. The server can remain stopped. Run from the repository root.

```powershell
$env:RUN_POSTGRES_TESTS = '1'
try {
    backend\.venv\Scripts\python.exe -m pytest backend/tests -q --tb=no
} finally {
    Remove-Item Env:RUN_POSTGRES_TESTS
}
```

For PostgreSQL tests alone, replace `backend/tests` with
`backend/tests/integration` in that command. Without explicit opt-in pytest
skips the integration cases when collecting the entire directory.

### Alembic

Run Alembic from `backend/`. These checks inspect the revision directory and
generate an offline SQL preview without connecting to PostgreSQL.

```powershell
Push-Location backend
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe -m alembic upgrade head --sql
Pop-Location
```

The initial head is `ad50850ad985`. The offline preview shows the complete
upgrade from an empty database. To check an already migrated database, run
these commands from the repository root. The current revision should match
the head and Alembic should report no new upgrade operations.

```powershell
Push-Location backend
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe -m alembic check
Pop-Location
```

For a new, empty project database, first confirm the intended target, inspect
the schema for conflicts and review the preview. Apply the reviewed revision
from the repository root with the following commands.

```powershell
Push-Location backend
.\.venv\Scripts\python.exe -m alembic upgrade head
Pop-Location
```

The online environment uses the same settings and engine factory as FastAPI. Offline
mode needs only the PostgreSQL dialect. Future mapped classes should inherit
from `Base` and be imported in `backend/app/models/__init__.py` so that
Alembic sees their metadata. When schema work is authorized, use
`revision --autogenerate`, review the proposed SQL and track revision files
in `backend/alembic/versions/` before applying reviewed changes with
`upgrade head`. Avoid automatic schema creation in application code.

## Reproduce the pilot analysis on Windows

Keep the five original files read-only and outside version control.
In the root `.env`, enter `PILOT_DATA_DIR=` followed by the absolute directory
path on the same line. The script reads `ndr_events.jsonl` and
`sample_conversations.jsonl` there. A process environment variable takes
precedence over the file. The optional command-line directory overrides both.

Run from the repository root in PowerShell.

```powershell
backend\.venv\Scripts\python.exe scripts\analyze_pilot.py
# Optional override for a different local copy
backend\.venv\Scripts\python.exe scripts\analyze_pilot.py --data-dir "PATH_TO_PILOT_FOLDER"
```

A successful run replaces `docs/pilot_analysis.md`. Missing inputs or invalid
records stop the run before replacement. Check the reported line locally
without sharing its contents. Only reviewed category labels appear by name.
New labels are grouped under “Other (unreviewed)” until reviewed for privacy.

Run just the standard-library analysis tests without the pilot pack.

```powershell
backend\.venv\Scripts\python.exe -m unittest discover -s backend/tests -p test_analyze_pilot.py -v
```

## Development roadmap

- **Phase 1** — Establish the project layout, local Python environment and privacy safeguards.
- **Phase 2** — Document discovery and reproduce the pilot analysis with tests.
- **Phase 3** — Add the FastAPI foundation, typed configuration and liveness tests.
- **Phase 4A** — Add PostgreSQL readiness, reusable sessions and Alembic infrastructure.
- **Phase 4B** — Model tenant-scoped delivery recovery and apply the initial schema.
- **Phase 5A** — Read and validate sandbox responses with bounded retries and pagination.
- **Phase 5B** — Implement confirmed, idempotent TMS writes and reconciliation.
- **Phase 5C** — Add intake, local privacy controls, polling and operation recovery.
- **Phase 6A** — Handle multilingual chat, confirmations, reminders and takeover.
- **Phase 6B.2** — Add optional model-assisted interpretation. Controlled live checks progressed from 2/5 to 3/5 to 5/5.
- **Phases 10B–10C** — Reviewed the paid comparison and reran both offline suites.
- **Phase 11A** — Prepared the image recipe, production checks and release guide.
- **Phase 7** — Implement the evaluation contracts and verify through local HTTP.
- **Phase 10A** — Establish the reproducible offline G1 baseline before model integration.
- **Phase 12 / 13A** — Check the deployed service, audit the submission and verify regression results.
- **Phase 9** — Monitor cases and support customers in the operations console.
- **Pending** — Authorize live synthetic evaluator writes and confirm timing with operations.

## AI assistance log

| Stage | Assistance | Verification and limits |
| --- | --- | --- |
| Phase 1 | Codex prepared the directory structure, ignore rules, configuration template and documentation. | Verified the local Python 3.12 environment. The brief and transcript were unavailable during initial setup. No product behavior or performance was evaluated. |
| Phase 1 follow-up | Codex reviewed the pilot documents, inspected both JSONL schemas locally and documented `PILOT_DATA_DIR`. | Counts matched the pilot README (2,000 events and 300 sample conversations). These are dataset sizes, not performance results. |
| Phase 2 | Codex drafted the discovery note, wrote the local analysis script and synthetic tests, and generated the report. | Ran the analysis and 10 tests. Proposed metrics still need client review. No live outcomes were measured. |
| Phase 3 | Codex added FastAPI configuration, the health route, dependency pins, tests and Windows instructions. | All 22 tests passed. Checked health, documentation, schema and a missing route on local Uvicorn without credentials. No external integration was tested. |
| Phase 4A | Codex implemented PostgreSQL sessions, readiness, Alembic setup and offline tests. | 33 tests and the offline Alembic checks passed. No migrations were applied. |
| Phase 4A verification | Codex repeated the live Neon checks after the developer refreshed the local database connection configuration. | The earlier authentication failure was resolved. The exact cause was not established. Direct psycopg and SQLAlchemy each ran `SELECT 1` successfully. `GET /health/ready` returned HTTP 200. |
| Phase 4B | Codex inspected the pilot schemas, implemented the models, generated and reviewed the migration, applied it to the empty target schema and documented the architecture. | All 36 offline and 22 PostgreSQL tests passed. The live schema matched the models, all nine tables were empty after rollback and both health checks returned HTTP 200. No real customer data was imported. |
| Phase 5A | Codex reviewed the official TMS documentation and live field types, implemented the synchronous read client, and wrote synthetic tests and an opt-in verifier. | 95 offline tests and 22 rollback-only PostgreSQL tests passed. A limited sandbox run checked two pages, both AWB reads and two pincodes. Both health routes returned 200. No TMS writes or ingestion occurred. |
| Phase 5B | Codex inspected synthetic write responses, added typed POSTs, encrypted operation snapshots, STOP suppression, recovery and tests. | 169 tests passed. The opt-in direct client check verified five actions on fresh fictional shipments and one reattempt event after replay. The durable service used synthetic keys and a mocked TMS. The local encryption key was unset. No migration was needed. |
| Phase 5B follow-up | After the developer configured encryption, Codex verified a durable Neon and sandbox reschedule, blocked writes after failed shipment lookups and updated live pagination checks. | 178 tests passed including PostgreSQL tests. Replay retained one operation and one booking. Both health checks returned 200. The read-only sample covered 100 distinct events from a reported 2,006. |
| Phase 5C | Codex implemented tenant and customer HMACs, credential retention, local privacy controls, AWB ingestion, optional polling and durable recovery. | Applied the additive Neon migration. 218 tests passed, including the isolated verifier with synthetic TMS responses. Both health checks returned 200. Live sandbox intake awaits identity key setup. No messages or sandbox writes were sent. |
| Phase 6A | Codex reviewed the client references and aggregate patterns from 499 customer turns, built deterministic multilingual chat, protected drafts, confirmations, takeover and reminders, and recorded eight synthetic demos. | 280 tests passed including the rollback-only Neon chat test with a mock TMS. Both health routes returned 200. No live shipment changes or AI calls. The demos do not measure intent accuracy or delivery success. |
| Phase 7 | Codex implemented both opt-in HTTP contracts, signed IDs, safe errors, contract tests and the isolated live verifier. | Real loopback HTTP against Neon and fresh sandbox fixtures verified a Hindi reschedule, one booking after replay and a separate STOP. After this run, additional ambiguous-date and remote-state guards were covered by synthetic tests. Full suite passed 330 tests. Final deployed URL verification remains pending. |
| Phase 10A | Codex implemented offline replay, stateful mock TMS, scoring, cost tracking, synthetic tests and aggregate reports without changing the engine. | Two complete runs agreed on every non-timing field. 246/300 actions and 191/300 strict outcomes matched. All 351 tests passed. One expected STOP was missed and all 55 address writes failed strict comparison. No live sandbox writes or external model calls. |
| Phase 6B.1 | Codex diagnosed aggregate failures, improved local multilingual intent and address parsing, protected baseline output names and added 73 synthetic regression tests. | 424 tests passed including PostgreSQL integration. The same 300 previously analyzed cases matched all action and strict checks with mock TMS. Supplemental notes matched 248/300. No external model calls or live shipment changes. |
| Phase 6B.2 | Codex froze 60 synthetic challenges, integrated the SDK with categorical inputs, added budget reservations and applied the ledger migration. | 477 tests passed. Disabled replay retained 300/300 official strict matches and 29/60 synthetic matches. The verifier ran only against a mocked provider. No paid calls, live model accuracy or actual billing measurements. |
| Phase 6B.2 live review | The developer ran the live check. Codex reconciled the aggregate ledger, corrected Hinglish detection, clarified interpretation instructions and strengthened verification without another paid call. | 2/5 routes matched, 3 clarifications, no recorded provider failures. 1,313 input and 149 output tokens cost an estimated $0.0007636. All 460 offline tests passed. The cause of each clarification remains unknown. |
| Phase 6B.2 second live review | The developer reported 3/5 routes and two unknown intents. Codex reconstructed the five safe inputs, retained grammatical labels, revised instructions and added per-case diagnostics. | The live run failed at an estimated $0.0008428. All 496 tests passed after the changes, including 11 new offline cases. No new paid calls. Which two scenarios returned unknown remains unverified. |
| Phase 6B.2 third live review | The developer ran the revised verifier. Codex documented the 2/5 → 3/5 → 5/5 progression without making another API call. | PASS. Five reservations, five accepted interpretations and five verified routes. 1,931 input and 155 output tokens, zero unknown usage, estimated $0.0010204. The 60-case hybrid benchmark remains pending. |
| Phase 8 | Codex implemented RescueDesk, the cookie-bound customer API, demo reservations and browser fixtures. It applied the additive migration and corrected mobile layout and response-loss handling. | The first full run had one PostgreSQL failure. The complete rerun passed 505 tests. Seven Chrome tests passed with mock TMS at four viewport widths. TypeScript, ESLint, the production build and a read-only PostgreSQL session check passed. No live shipment or paid model calls for this phase. |
| Phase 9 | Codex built the scoped operations API, dashboard, support inbox, review queue, policy editor and customer synchronization. It reviewed screenshots and corrected tie ordering in the shipment timeline. | 513 backend tests passed, including rollback-only PostgreSQL checks. Eight Chrome tests passed using an isolated database and mock TMS. The two-tab flow covered takeover, operator delivery, release, resumed automation and STOP. TypeScript, ESLint and the production build passed. No paid calls or live shipment changes. |
| Phase 10B | Codex added the checksum-guarded paired evaluation runner, spend limits, aggregate reports, cost calculator and offline regression tests. | The original scorer and new runner both measured 29/60. One English opt-out was missed. All 524 backend tests passed using mocked AI and isolated PostgreSQL checks. No paid evaluation, live TMS writes or engine changes. |
| Phase 10B.1 | The developer ran the live hybrid comparison. Codex reviewed the saved aggregates. | 29/60 → 35/60, one missed STOP in each arm and one incorrect hybrid modification. Estimated model spend $0.001834. |
| Phase 10C | Codex extended multilingual interpretation and safety tests and checked model disagreement. | Offline 60/60 synthetic and 300/300 supplied strict outcomes after studying both sets. Historical reports and scoring preserved. No new paid calls. |
| Phase 11A | Codex prepared the two-stage image, production browser controls, worker capacity limit and deployment guide. | The initial HTTP cookie test expected validation before authentication. After testing both HTTP and HTTPS, 562 backend tests passed including PostgreSQL and compiled assets. Eight Chrome tests passed. Docker unavailable. No deployment. |
| Phase 11B | Codex checked the Render Blueprint against the published schema, added configurable reminder scans, tested cold-start timing and HTTPS origin isolation, and documented manual migrations. | Neon matched 8a0c430ae121 in a read-only transaction. 563 backend and eight Chrome tests passed. Local Uvicorn startup and shutdown passed. No Docker build, external deployment, paid AI requests or live shipment changes. |
| Phases 12 and 13A | Codex audited the owner-deployed Render service and repository, fixed fresh-browser demo sign-in, added a guarded evaluator verifier and documented evidence. | 576 backend and eight Chrome tests passed. Public routes and readiness passed. Offline replays matched 300/300 and 60/60 analyzed cases. No paid calls or live writes. Public success contracts and real payment links remain unverified. |
