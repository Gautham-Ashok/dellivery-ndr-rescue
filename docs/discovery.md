# Dellivery NDR Rescue — M1 discovery

## 1. Problem and business impact

About 18% of cash-on-delivery (COD) shipments fail on the first attempt. Each return to origin (RTO) costs the brand ₹150–₹200 in two-way freight. Brands are leaving over high return rates. The immediate opportunity is to reach customers while couriers can still act on a correction.

## 2. Users and stakeholders

- **Customers** need to correct delivery details, decline an order or stop messages in their language.
- **NDR desk agents** need conversation history and immediate control of any case.
- **Operations managers** need to see unresolved cases, verified rescues and cost per rescue.
- **Direct-to-consumer brands** bear return costs and expect agents to respect commercial policies.
- **Delivery partners** need one accurate instruction for the next run. Duplicate bookings can incur penalties.

## 3. Current and proposed workflow

**Today.** A failed attempt generates a non-delivery report (NDR). The 40-person Gurugram desk works from a spreadsheet and calls customers. Agents reach roughly 35%, often after the courier has marked the shipment for return.

**Proposed.** Poll the transport management system (TMS), check opt-out status and open a multilingual web chat. Establish what went wrong, validate the correction and ask for explicit confirmation before changing a shipment. Record the outcome in the TMS for the next courier run. Agents can take over at any point. After silence, send one reminder, then hand off. Agree both delays with the desk.

## 4. Pilot dataset findings

All 2,000 sandbox events are COD. Two problems account for 60.95% of cases. Customers were unreachable in 757 (37.85%) and addresses needed correction in 462 (23.10%). Customers requested later delivery in 270 (13.50%), refused delivery in 266 (13.30%) and lacked payment in 245 (12.25%).

Preferences were Hindi 675, English 452 and Tamil 260. Another 613 (30.65%) had no preference recorded. Of 300 evaluation conversations, 88 use Hinglish and 21 contain no reply. Offer a language choice and adapt to the reply. These examples describe test coverage. They cannot establish production response or delivery rates.

<div style="break-before: page"></div>

## 5. Success metrics

The brief sets four-week outcome targets. Dashes indicate missing figures. Confirm the proposed denominators, observation window and cost inclusions with operations before launch.

| Metric | Baseline | Target | Proposed measurement |
| --- | --- | --- | --- |
| RTO rate | 31% | <24% | Returns / all pilot-brand shipments |
| Re-attempt success | — | >70% | Verified deliveries / completed re-attempts |
| Median resolution time | — | <2 hours | Median time from failed attempt to recorded closure |
| First outreach latency | — | All within 30 min | Failed attempt to first chat delivery, count missed contacts |
| Customer response | — | — | Cases with replies / cases with delivered outreach |
| Rescue rate | — | — | Verified deliveries after correction / eligible NDR shipments |
| Cost per rescue | — | Explain above ₹10 | Agreed pilot costs / verified rescues |
| Duplicate writes | — | Zero double bookings | Count repeated TMS effects per intended change |

Track sends, delivered contacts and replies separately. The 35% phone reach figure cannot establish chat response. An RTO can resolve a case. A confirmed correction or scheduled re-attempt counts as a rescue only after verified delivery. Report pending cases separately.

## 6. Scope and non-scope

Support English, Hindi, Hinglish and Tamil. Offer morning, afternoon or evening from today through day three, excluding Sundays. Collect house number, landmark and pincode for corrections. Offer prepaid conversion through a TMS-issued payment link. If customers insist they never ordered, confirm RTO. Redirect unrelated requests and close abusive exchanges politely.

Proposed exclusions are payment processing, refund approval, courier routing and production WhatsApp integration.

## 7. Risks and mitigations

- Poll 50 records per page to recover dropped webhooks. Limit traffic to 30 requests per minute per key.
- Back off after HTTP 500s. If a response is lost after a successful write, reuse the same `Idempotency-Key` on retry and reconcile before rebooking.
- Validate pincode serviceability with the TMS. Read back corrections and escalate uncertain translations.
- Remove personal details from prompts and logs. Block refund, discount and free-delivery promises.
- On STOP, suppress outreach immediately, cancel reminders and register TMS opt-out. Pause automation during human takeover.

## 8. First-week rollout measurement

Start with a small cohort. Randomly assign eligible shipments within brand and failure reason to chat or manual calls. Monitor latency, handoffs and errors daily. Review disputed outcomes with agents. Pause automation after any duplicate booking or opt-out breach. Compare groups over equal follow-up periods and revisit pending deliveries at week four.

*Sources include the pilot pack v1.1 client_brief.md, kickoff_transcript.md and README.md. Counts come from both JSONL files.*
