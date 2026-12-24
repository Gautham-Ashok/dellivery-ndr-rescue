# RescueDesk on Railway

## One-service pilot

Use a dedicated Railway environment and the existing Neon database. Take a restore point and check the target branch before applying migrations. Confirm that processing any existing pending operations is authorized before enabling recovery. A new deployment can resume previous work.

1. Create one service from the reviewed repository revision. Set root directory to `/`, builder to Dockerfile and path to `Dockerfile`. Leave custom build and start commands blank. Node 24 builds the locked frontend. Python 3.12 runs the API and serves the compiled files as an unprivileged user. Never pass credentials as Docker build arguments or Vite variables.
2. Use one replica in [Singapore](https://docs.railway.com/deployments/regions), one Uvicorn worker, no volume, no serverless sleep and no autoscaling. Choose restart on failure with three retries. Pause automatic deployments during judging. Set [overlap to 0 seconds and draining to 300 seconds](https://docs.railway.com/deployments/deployment-teardown). Let in-flight work drain and avoid changing releases under evaluator load. The per-key limiter cannot coordinate old and new processes during a rollout.
3. Under Settings → Networking → [Generate Domain](https://docs.railway.com/networking/public-networking), use Railway's assigned port. The image binds `0.0.0.0:$PORT`. Set FRONTEND_URL to the exact public HTTPS origin before accepting users. Use that one domain for both the browser and API. TLS terminates at Railway. The server ignores forwarded headers and does not construct public links from the proxy host.
4. Enter the variables below on the service. Use sealed variables for secrets where available. Set the [pre-deploy command](https://docs.railway.com/deployments/pre-deploy-command) at repository root to

   ```sh
   python -m alembic -c backend/alembic.ini upgrade head
   ```

   Head at preparation time is `8a0c430ae121`. There is no new migration in this sprint. A failed migration should block promotion. Never reset Neon or run migrations on every web start.
5. Configure an HTTP [health check](https://docs.railway.com/deployments/healthchecks) at `/health/ready`, timeout 300 seconds. This probes PostgreSQL with SELECT 1. It cannot verify schema completeness, TMS, AI or worker progress. Use `/health` for process liveness.

## Service variables

Use the values below for judging. Rows marked omit require no variable. Keep the same identity and encryption keys across releases and restarts.

| Variable | Value |
|---|---|
| APP_ENV | production |
| FRONTEND_URL | https://YOUR-GENERATED-DOMAIN (no path) |
| DATABASE_URL | Existing direct Neon secret including TLS options |
| PAYLOAD_ENCRYPTION_KEY | Existing Fernet secret |
| IDENTITY_HMAC_KEY | Existing separate secret, at least 32 characters |
| TMS_API_KEY | Existing sandbox secret |
| OPS_ACCESS_KEY | Independent operator secret, at least 32 characters, or omit for browser demo only |
| EVAL_ENABLED | true for judging, false afterward |
| TMS_BASE_URL | https://d2fx6o52qv8n2b.cloudfront.net |
| PAYMENT_LINK_HOST | Omit unless the exact HTTPS payment hostname has been verified |
| CREDENTIAL_RETENTION_HOURS | 24 |
| POLLING_ENABLED | false for on-demand judging |
| POLL_INTERVAL_SECONDS | 300 |
| POLL_BATCH_SIZE | 5 |
| RECOVERY_ENABLED | true after reviewing pending work, otherwise false |
| RECOVERY_INTERVAL_SECONDS | 60 |
| RECOVERY_BATCH_SIZE | 5 |
| REMINDERS_ENABLED | true |
| REMINDER_DELAY_MINUTES | 30 |
| HANDOFF_DELAY_MINUTES | 60 |
| OPENAI_ENABLED | false |
| OPENAI_API_KEY | Omit |
| OPENAI_MODEL | gpt-4.1-mini |
| OPENAI_MAX_DAILY_COST_USD | 0.50 |
| OPENAI_MAX_TOTAL_COST_USD | 3.00 |
| OPENAI_TIMEOUT_SECONDS | 6 |
| OPENAI_MAX_OUTPUT_TOKENS | 180 |
| OPENAI_INPUT_USD_PER_MILLION | 0.40 |
| OPENAI_OUTPUT_USD_PER_MILLION | 1.60 |
| OPENAI_INR_PER_USD | 85 |
| APP_NAME | Dellivery NDR Rescue |
| APP_VERSION | 0.1.0 |
| PORT | Railway supplies this automatically |
| PILOT_DATA_DIR | Omit |

The supplied evaluation files and local drive are unnecessary at runtime. Leave polling off unless feed ingestion is intentional. On-demand evaluation still works. Background attempts stop at 20 shared requests per rolling minute, leaving ten of the 30 per key for foreground use when only background work has run. Provider cooldowns and competing interactive requests can still cause delays. Avoid running a second instance against the same key.

## Verification and rollback

Before release on a Docker host, run these in separate PowerShell terminals. This local smoke test has no secrets or connected database.

```powershell
docker build -t rescuedesk:pilot .
docker run --rm -p 127.0.0.1:8080:8080 -e PORT=8080 rescuedesk:pilot
```

```powershell
Invoke-RestMethod http://127.0.0.1:8080/health
(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8080/ops/review).StatusCode
```

Without database settings readiness should return 503. After release check both health paths for 200, reload /chat and /ops/review, and check /api/missing for JSON 404. Check secure cookies, same-origin POSTs, worker progress and pending reviews. An empty JSON POST to /api/eval/conversations should return 422 when enabled. Use only a fresh, authorized fictional shipment for a full evaluator smoke test. Treat the signed conversation URL as a secret. Restrict infrastructure log access and verify path redaction at the hosting layer before sharing logs. Application access logs are disabled.

For a bad release, stop new traffic and inspect pending writes before retrying. Use Deployments → previous healthy deployment → menu → [Rollback](https://docs.railway.com/deployments/deployment-actions) within the retention window. Recheck restored variables, especially keys and worker flags. If unavailable, redeploy a known compatible commit. Rolling the application back leaves Neon changes and remote bookings intact. Verify schema compatibility first, prefer a forward migration, and reconcile uncertain operations with their existing keys. Never recreate bookings or automatically downgrade the database. Repeat the health and route checks before reopening.
