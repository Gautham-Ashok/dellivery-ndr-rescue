# RescueDesk verification record

25 December 2026 · [Render deployment](https://rescuedesk-ndr.onrender.com/) · local base revision `28ec71b2b5d952af23429e942ba3b9a49f35dcc3` plus uncommitted audit changes. The public build predates the browser fix. Its exact Git SHA was not exposed. The owner confirmed OPENAI_ENABLED=false. No paid calls, new sandbox fixtures, valid evaluator turns or shipment changes were authorized or executed.

## Public HTTPS checks

| Probe | Observed result |
|---|---|
| First homepage request | 200 in 22,630 ms |
| Immediate repeat on the same client | 200 in 84 ms |
| GET /health | 200 in 76 ms, expected liveness shape |
| GET /health/ready | 200 in 1,820 ms, ready and connected |
| JS and CSS from the live shell | Both 200. No exact locally configured secret matches |
| GET /chat, /ops and /ops/{shipments,conversations,review,analytics,settings} | 200 for every page |
| Chrome navigation and refresh | All eight paths including home returned 200 on both loads. Five scenario options, six console entry screens. 16 same-origin API requests, zero localhost requests or page exceptions |
| Customer session | 200, host-prefixed Secure HttpOnly SameSite=Strict cookie and no-store |
| An unrelated Render subdomain | Preflight rejected with 400 and no allowed origin. Empty demo POST rejected with 403. The configured origin without a cookie received 401 |
| Unknown API, /docs, /openapi.json | 404. No traceback observed |
| Both evaluator paths | GET returned 405 with Allow POST. Empty JSON POSTs without credentials returned 422 and only the invalid_request detail. The message path used an invalid ID |

The latency pair includes connection setup and network conditions. The first request is consistent with a wake-up delay, but instance sleep was not independently observed. A single pair cannot establish a latency distribution. Chrome blocked non-GET traffic during navigation. Empty POST validation probes ran separately with no valid payload, credential or session. They establish route reachability and input rejection only.

## Independent read-only TMS checks

The configured sandbox reported 2,011 open events. Two 50-row pages contained 100 distinct events. AWB lookup and shipment matched and one timeline entry was present. Both PIN examples were syntactically valid. One was serviceable and the other was unavailable. The basic checks used seven attempts. The limited search for earlier fictional prepaid fixtures brought the total to ten. No eligible pending synthetic payment link was found. The local trusted hostname was unset. No URL was followed or fabricated. Render's payment host setting was not independently inspected.

## Local evidence

- 576 backend tests passed in 106.24 seconds including 26 isolated PostgreSQL tests. Mocked failures included 500, 429, lost successful responses and stale leases. The booking replay checks one logical operation, one remote effect and stable request identity. No forced outage on Render.
- ESLint, TypeScript, Vite production build and eight Chrome tests passed. Local synthetic tests covered five scenarios, four languages, confirmation, reload, retries, escalation, takeover, paused automation, human reply, release, reporting, timeline, search, filtering, review, settings and visitor isolation. Multi-page results were verified by API tests. Chrome checked the disabled next-page control on one page. Layout widths were 375, 390, 768 and 1440 pixels.
- Fresh direct console entry initially failed locally with an expired-session error. Initializing a browser identity before demo login fixed this. A separate fresh context then saw zero cases while the first saw its own case. No shipment is created by sign-in.
- Offline replay in memory retained 300/300 supplied strict outcomes and 60/60 developer challenge routes, 24/24 strict writes and 12/12 bookings. No safety flags on the deterministic challenge. The initial intent proxy scored 32/44. Both datasets informed development. The [paid historical comparison](evaluation_review.md) still records one missed opt-out and one wrong hybrid change. No reports were overwritten.
- The discovery note rendered in two A4 pages in a local Chromium print check with 10.5 pt body text, 9.5 pt tables and the existing page break. Other print styles can change pagination.
- Security review covered 17 reachable commits and 269 distinct historical file blobs, commit messages, changes and frontend assets. No configured secret matches, credential-pattern hits after restricting assignments to one line, private environment files or raw dataset archives detected. No exact matches against the checked pilot names, phone numbers, street lines or shipment IDs. The template's credential values were blank. The local environment file was ignored and untracked. Router code contains localhost URL fallbacks. Chrome made no such requests. These checks cannot certify all possible secret formats, unreachable objects or provider logs.

## Controlled evaluator writes — NOT RUN on Render

Only after authorization, verify ownership of the fixed HTTPS domain and that AI remains off. Use a dedicated sandbox credential in local settings, stop competing tests and allow at least eleven minutes. From the repository root in PowerShell run

```powershell
backend\.venv\Scripts\python.exe -m scripts.verify_production --live-synthetic-writes
```

The script sends the configured sandbox credential to that deployment. It never accepts an AWB or alternate host, follows no redirects, and stops after an uncertain creation. Each target must come from its own verified 201 response. Twelve retained fictional shipments cover the following checks. Their records can affect operational metrics. Review partial results before any rerun.

| Scenario | Expected evidence | Local fixture | Render |
|---|---|---|---|
| English booking, changed preference, duplicate yes | Revised slot, exact success and one timeline event after replay | PASS | NOT RUN |
| Hinglish, Hindi and Tamil bookings | Localized proposals and confirmations with matching dates and slots | PASS | NOT RUN |
| Address, invalid then valid PIN, revised landmark | Rejection, new proposal, exact final address fields | PASS | NOT RUN |
| Prepaid | Verified mode and one effect. Separately check the link if a trusted host is configured | Mode PASS, host checks mocked | NOT RUN |
| Confirmed refusal | Confirmed RTO and one event | PASS | NOT RUN |
| Denial, abuse, unrelated request, human escalation | Expected clarification, closure, redirection or handoff and unchanged shipment | PASS | NOT RUN |
| STOP | Silence, remote opt-out and one event | PASS | NOT RUN |

The verifier checks unchanged remote state before confirmation and reads the shipment immediately after the response without polling for success. Only service-level tests establish internal ordering. Public success responses, an actual TMS payment URL and the latest UI build still need verification. Render Free can suspend timers. Due work resumes after startup with persisted suppression, reminder timestamps and operation leases. Exact wall-clock reminders, recovery and cold-start availability are not guaranteed.
