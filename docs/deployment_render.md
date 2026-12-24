# RescueDesk on Render Free

Use one Docker web service with the existing Neon database. This is a competition demo configuration. It cannot guarantee continuous background execution. The [Railway instructions](deployment.md) remain available.

## Before connecting

1. Review and commit all required files, including the root Dockerfile, .dockerignore, backend, migrations, frontend lockfile and render.yaml. Render builds a Git revision. Local changes are invisible until the selected branch is published. Keep .env and datasets out of Git.
2. Confirm the Neon project and branch. Use the existing TLS connection string and exactly the same payload and identity keys. Check pending operations before enabling recovery, since deploys can resume previously authorized writes. Never run a local worker or Railway copy against the same tenant at the same time.
3. Check the migration revision as described below. Leave any pre-deploy command empty. Choose **one** of the following service creation methods.

## Blueprint

In the [Render Dashboard](https://dashboard.render.com/), choose New → Blueprint. Connect the Git provider, grant access to the RescueDesk repository, select the reviewed branch (currently main) and use the root render.yaml. Name the Blueprint rescuedesk-pilot. Review the proposed single Free service and enter the five prompted settings. The [Blueprint reference](https://render.com/docs/blueprint-spec) describes sync: false for initial prompts. Later changes to these values belong in the service's Environment tab.

If the public domain is unknown, initially set FRONTEND_URL to https://unconfigured.invalid. This deliberately blocks browser writes. After creation, copy the service's actual HTTPS origin, update FRONTEND_URL and save with a redeploy. Do not share the service until this is complete. If existing operations have not been reviewed, use manual setup with recovery disabled until reviewed.

## Manual dashboard alternative

Choose New → Web Service → Git Provider. Connect the repository and select the reviewed branch. Use the following settings for a [Docker web service](https://render.com/docs/web-services).

| Field | Value |
|---|---|
| Name | rescuedesk (use a unique suffix if required) |
| Region | Singapore |
| Language / runtime | Docker |
| Root directory | Leave blank for repository root |
| Dockerfile path | ./Dockerfile |
| Docker build context | . |
| Docker command override | Leave blank to use the image CMD |
| Instance type / count | Free / 1 |
| Health check path | /health |
| Auto-deploy | Off |
| Shutdown delay | 300 seconds where available |
| Disk, Render database, separate worker | None |

Enter the service variables below, select Deploy Web Service and inspect the Events tab. Copy the assigned https://…onrender.com origin exactly, without a trailing slash, path or port. Save the corrected FRONTEND_URL and redeploy. Keep the default Render subdomain enabled. Use the same hostname for chat and operations.

## Environment checklist

Required rows include explicit judging settings even where the application has a default. Optional values shown are defaults unless marked otherwise. Render supplies PORT (normally 10000). The image uses it dynamically.

| Name | Requirement | Value |
|---|---|---|
| APP_ENV | Required | production |
| FRONTEND_URL | Required | Exact assigned HTTPS origin |
| DATABASE_URL | Required secret | Existing direct Neon URL, retain TLS parameters |
| TMS_API_KEY | Required secret for browser demo | Existing development sandbox key |
| PAYLOAD_ENCRYPTION_KEY | Required secret | Existing Fernet key |
| IDENTITY_HMAC_KEY | Required secret | Existing distinct identity key, at least 32 characters |
| EVAL_ENABLED | Required for judging | true, disable after judging |
| OPENAI_ENABLED | Required for this profile | false |
| POLLING_ENABLED | Required for this profile | false |
| REMINDERS_ENABLED | Recommended | true |
| REMINDER_INTERVAL_SECONDS | Recommended | 360 on Render, application default 60 |
| RECOVERY_ENABLED | Recommended | true after pending work review |
| RECOVERY_INTERVAL_SECONDS | Recommended | 360 on Render, application default 60 |
| OPS_ACCESS_KEY | Optional secret | Omit for demo-only access |
| PAYMENT_LINK_HOST | Optional | Omit until the exact trusted payment hostname is verified |
| APP_NAME | Optional | Dellivery NDR Rescue |
| APP_VERSION | Optional | 0.1.0 |
| TMS_BASE_URL | Optional | https://d2fx6o52qv8n2b.cloudfront.net |
| CREDENTIAL_RETENTION_HOURS | Optional | 24 |
| REMINDER_DELAY_MINUTES | Optional | 30 after first contact unless brand policy overrides |
| HANDOFF_DELAY_MINUTES | Optional | 60 after actual reminder |
| RECOVERY_BATCH_SIZE | Optional | 5 |
| POLL_INTERVAL_SECONDS | Optional, inactive | 300 |
| POLL_BATCH_SIZE | Optional, inactive | 5 |
| OPENAI_API_KEY | Optional | Omit |
| OPENAI_MODEL | Optional, inactive | gpt-4.1-mini |
| OPENAI_MAX_DAILY_COST_USD | Optional, inactive | 0.50 |
| OPENAI_MAX_TOTAL_COST_USD | Optional, inactive | 3.00 |
| OPENAI_TIMEOUT_SECONDS | Optional, inactive | 6 |
| OPENAI_MAX_OUTPUT_TOKENS | Optional, inactive | 180 |
| OPENAI_INPUT_USD_PER_MILLION | Optional, inactive | 0.40 |
| OPENAI_OUTPUT_USD_PER_MILLION | Optional, inactive | 1.60 |
| OPENAI_INR_PER_USD | Optional, inactive | 85 |
| PILOT_DATA_DIR | Omit | Local offline evaluation only |
| PORT | Platform-managed | Leave unset |

For privileged staff access only, generate a separate random password of at least 32 characters with a password manager. Save OPS_ACCESS_KEY in the service Environment tab and share privately with authorized staff only. Without it, the public customer demo works and **Open demo workspace** is restricted to that browser's recent demos. No operator secret belongs in the frontend or evaluator.

[Render makes environment variables available as Docker build arguments](https://render.com/docs/docker). The Dockerfile declares no secret ARG, does not copy .env and builds the UI without VITE secrets. Keep it that way. Production uses Secure, HttpOnly, SameSite=Strict host cookies. Private writes require the configured HTTPS origin, the X-RescueDesk header and same-origin fetch metadata when present. Proxy headers cannot authorize an alternate host. Public evaluator POSTs require no browser login. Protect signed conversation paths in infrastructure logs.

## Manual Neon migrations

Render restricts the [pre-deploy command](https://render.com/docs/deploys) to paid services. From the repository root in PowerShell with the reviewed revision and existing local settings, run

```powershell
$python = ".\backend\.venv\Scripts\python.exe"
& $python -m alembic -c backend/alembic.ini heads
& $python -m alembic -c backend/alembic.ini current
```

Both should identify 8a0c430ae121 for this release. A read-only Neon query confirmed this revision during preparation. No upgrade is needed. If a future version adds migrations, confirm the branch and restore point, review the SQL and compatibility with the running version, pause conflicting work, then run the following once from a trusted machine before promotion.

```powershell
& $python -m alembic -c backend/alembic.ini upgrade head
if ($LASTEXITCODE -ne 0) { throw "Stop deployment and review migration status" }
& $python -m alembic -c backend/alembic.ini current
```

Never stamp over a mismatch, reset the database or put upgrades in the container startup command.

## Compute, sleep and restart

[Render health checks](https://render.com/docs/health-checks) run every few seconds. /health answers in memory. /health/ready runs SELECT 1 against Neon, so use it manually. A green liveness check can coexist with a database outage or incorrect migration.

[Render Free](https://render.com/docs/free) can sleep after 15 minutes without inbound traffic. A new request can take roughly a minute to wake it. An evaluator with a short timeout may fail on its first request. Free resource exhaustion can also suspend service. Avoid synthetic keep-alive traffic. A continuously running service is needed for strict timing guarantees.

- Both enabled jobs first check after up to 60 seconds of process uptime. Subsequent checks wait 360 seconds after each cycle. This reduces idle scans from about 60 to 10 per job per active hour. Recovery checks stale credentials and due operations. Neither job can run during sleep. Neon usage also depends on actual browser traffic, connection activity and database settings. Watch Neon consumption.
- Reminders read stored deadlines and recheck ownership, replies, suppression and remote status. The locked transaction records one reminder and a new handoff deadline. Delayed reminders and handoffs can run late. Users cannot rely on exact 30/60-minute delivery.
- Recovery claims due operations with bounded leases and uses the original encrypted snapshot and idempotency key. Uncertain outcomes may require human review. Expired tenant credentials must never fall back to the demo key. SIGTERM initiates shutdown, but a forced stop can leave work until the next eligible cycle.
- Scheduled ingestion stays off. On-demand evaluator and browser ingestion still work. If polling is later enabled, the in-memory queue disappears on restart and scanning resumes from the feed using persisted deduplication. There is no continuous polling guarantee.
- Neon retains messages, suppression and pending proposals. Browser demo access expires after two hours. A restart does not renew sessions or credential retention. The in-process rate limiter resets, so avoid overlapping deployments and respect TMS cooldowns.

## Verification and troubleshooting

Replace the example origin. These checks create no shipments.

```powershell
$base = "https://YOUR-SERVICE.onrender.com"
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/health/ready"
foreach ($path in @("/", "/chat", "/ops/review")) {
  (Invoke-WebRequest -UseBasicParsing "$base$path").StatusCode
}
try {
  Invoke-RestMethod "$base/api/eval/conversations" -Method Post -ContentType "application/json" -Body "{}"
} catch {
  [int]$_.Exception.Response.StatusCode
}
```

Expect both health checks and all pages to return 200. The empty evaluation request should return 422. A 404 suggests the wrong revision or EVAL_ENABLED=false. The public contracts remain POST /api/eval/conversations with awb and tms_api_key, then POST /api/eval/conversations/{id}/messages with text. A valid start returns conversation_id and messages. Turns return messages. Use only separately authorized fictional shipments for future end-to-end verification.

For 403 on chat or ops, check the exact origin, HTTPS and current browser session. For 503 readiness, check Neon status, TLS and service secrets privately. For slow first requests, wait for the service to start and recheck health before retrying any operation. Never issue a replacement booking because a response was lost. For failed builds, verify the selected revision includes the Dockerfile, lockfile, application and migrations.

For [rollback](https://render.com/docs/rollbacks), pause traffic, select the previous healthy deploy under Events, choose Rollback and confirm. If unavailable, manually deploy a known compatible commit. Recheck environment values, migration compatibility, pending leases and public routes. Rolling back code does not undo Neon data or TMS writes. Reconcile outstanding operations with their original keys.
