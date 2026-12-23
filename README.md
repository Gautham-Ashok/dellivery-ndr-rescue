# Dellivery NDR Rescue

Dellivery NDR Rescue is a solo Forward Deployed Engineer competition project
for recovering failed deliveries through multilingual customer conversations.

## Problem

A non-delivery report (NDR) records a failed delivery attempt. Operations
teams still need to learn what the customer wants, confirm the next step
and record it in the transport management system (TMS). A customer reply
can be ambiguous, especially across languages. Acting on a misunderstood
reply could change a shipment without the customer's consent.

## Proposed solution and planned features

1. Receive an NDR from the TMS and open a recovery case.
2. Use a WhatsApp-style web chat to ask the customer how to proceed in
   their preferred language. Keep personal information out of model prompts and logs.
3. Ask for explicit confirmation before changing a shipment. Honor STOP
   immediately and route unresolved cases to a person.
4. Apply deterministic rules to confirmed outcomes and update the TMS.
   Retrying a write should never apply the same change twice.
5. Show case progress and handoffs on an operations dashboard.

## Current status

**Phase 2 covers discovery and offline dataset analysis.** Read the
[M1 discovery note](docs/discovery.md) for the problem, scope, risks and proposed
measurements. The [pilot analysis](docs/pilot_analysis.md) contains aggregate
counts from the supplied files. The server, database, chat, dashboard, model
integration and evaluation endpoints are still planned.

## Technology stack

| Area | Technology | Status |
| --- | --- | --- |
| Runtime | Python 3.12 | Local environment verified |
| API | FastAPI | Planned |
| Storage | PostgreSQL and SQLAlchemy | Planned |
| Web interface | React, Vite, TypeScript and Tailwind CSS | Planned |
| Integrations | HTTPX and OpenAI API | Planned |
| Tests | Python unittest for analysis, Pytest for application tests | Analysis tests implemented |

## Local setup on Windows

From the repository root, create the environment once and check its interpreter.

```powershell
py -3.12 -m venv backend/.venv
backend\.venv\Scripts\python.exe --version
```

If the launcher cannot find Python, check `python --version`. If it reports
3.12.x, use `python -m venv backend/.venv` instead. The analysis and tests
use only the Python standard library.

Use `.env.example` as a template for a private `.env`. Set `PILOT_DATA_DIR`
to the directory containing the five original pilot files. Keep them read-only
and outside version control. Evaluation defaults to disabled.

## Reproduce the pilot analysis on Windows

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

Run the tests with temporary synthetic records, without the pilot pack.

```powershell
backend\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v
```

## Development roadmap

- **Phase 1** — Establish the project layout, local Python environment and privacy safeguards.
- **Phase 2** — Document discovery and reproduce the pilot analysis with tests.
- **Planned** — Verify endpoint contracts and clarify reminder and handoff timing
  before defining the API and storage model.
- **Planned** — Implement NDR intake, conversation handling, confirmation and
  TMS updates in small increments with tests for each business rule.
- **Planned** — Build the chat and dashboard, then verify the complete workflow
  and required evaluation contracts.

## AI assistance log

| Stage | Assistance | Verification and limits |
| --- | --- | --- |
| Phase 1 | Codex prepared the directory structure, ignore rules, configuration template and documentation. | Verified the local Python 3.12 environment. The brief and transcript were unavailable during initial setup. No product behavior or performance was evaluated. |
| Phase 1 follow-up | Codex reviewed the pilot documents, inspected both JSONL schemas locally and documented `PILOT_DATA_DIR`. | Counts matched the pilot README (2,000 events and 300 sample conversations). These are dataset sizes, not performance results. |
| Phase 2 | Codex drafted the discovery note, wrote the local analysis script and synthetic tests, and generated the report. | Ran the analysis and 10 tests. Proposed metrics still need client review. No live outcomes were measured. |
