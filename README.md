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

**Phase 1 covers repository setup only.** The project contains empty Python
packages, reserved directories, Git exclusions and a configuration template.
There is no runnable server, database schema, frontend, model integration,
evaluation endpoint or business test suite yet. All product features are planned.

## Technology stack

| Area | Technology | Status |
| --- | --- | --- |
| Runtime | Python 3.12 | Local environment verified |
| API | FastAPI | Planned |
| Storage | PostgreSQL and SQLAlchemy | Planned |
| Web interface | React, Vite, TypeScript and Tailwind CSS | Planned |
| Integrations | HTTPX and OpenAI API | Planned |
| Tests | Pytest | Planned |

## Local setup on Windows

From the repository root, create the environment once and check its interpreter.

```powershell
py -3.12 -m venv backend/.venv
backend\.venv\Scripts\python.exe --version
```

If the launcher cannot find Python, check `python --version`. If it reports
3.12.x, use `python -m venv backend/.venv` instead. No project dependencies
are needed for Phase 1.

Use `.env.example` as a template for a private `.env`. Set `PILOT_DATA_DIR`
to the directory containing the five original pilot files. Keep them read-only
and outside version control. Evaluation defaults to disabled. No application
reads these settings yet.

## Development roadmap

- **Phase 1** — Establish the project layout, local Python environment and privacy safeguards.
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
