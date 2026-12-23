"""Explicit sandbox-only probes. Each target must come from its own 201 response."""

import json
import sys
from datetime import datetime, timedelta
from uuid import uuid4

from backend.app.integrations.tms import TMSClient, TMSError
from backend.app.integrations.tms.client import BUDGET
from backend.app.integrations.tms.schemas import NDREvent
from backend.app.integrations.tms.writes import (
    IST, AddressUpdate, OptOutRequest, Prepaid, RTO, Reattempt, matches,
)


def create_once(client, reason):
    # Deliberately no creation retry, even on timeout, 429 or 500.
    name = "Synthetic QA " + uuid4().hex[:10]
    body = json.dumps({"customer_name": name, "language": "en", "reason_code": reason})
    deadline = client._limiter.clock() + BUDGET
    client._limiter.acquire(client._token, deadline)
    code, _, content = client._attempt(
        "/v1/sandbox/ndr", None, deadline, body_bytes=body.encode(), key=uuid4()
    )
    if code != 201:
        return None
    event = NDREvent.model_validate_json(content)
    if event.customer.name.get_secret_value() != name or event.reason_code != reason:
        return None
    return event.awb


def checks():
    day = datetime.now(IST).date() + timedelta(days=1)
    if day.weekday() == 6:
        day += timedelta(days=1)
    return [
        ("FUTURE_DELIVERY_REQUESTED", Reattempt(date=day, slot="morning", note="Synthetic QA")),
        ("ADDRESS_ISSUE", AddressUpdate(line1="Unit 42 Synthetic Test Block",
                                       landmark="Example test gate", city="Bengaluru",
                                       pincode="560038")),
        ("COD_NOT_READY", Prepaid()),
        ("CUSTOMER_REFUSED", RTO(reason="Customer confirmed refusal")),
        ("CUSTOMER_NOT_REACHABLE", OptOutRequest()),
    ]


def verify(client, reason, request):
    awb = create_once(client, reason)
    if awb is None:
        print(request.action, "creation_unverified")
        return False
    initial = client.get_shipment(awb)
    if any(row.event == request.event for row in initial.timeline):
        print(request.action, "unexpected_initial_state")
        return False
    key = uuid4()
    result = client.submit(awb, request, key, confirmed=True)
    if isinstance(request, Reattempt):
        replay = client.submit(awb, request, key, confirmed=True)
        print("Replay matched:", replay == result)
        if replay != result:
            return False
    after = client.get_shipment(awb)
    count = sum(entry.event == request.event for entry in after.timeline)
    passed = matches(request, after) and count == 1
    print(request.action, "verified:", passed, "matching events:", count)
    return passed


def main():
    if sys.argv[1:] != ["--live"]:
        print("Sandbox writes disabled. Use --live to create five synthetic NDRs.")
        return 2
    passed = 0
    with TMSClient() as client:
        for reason, request in checks():
            try:
                passed += int(verify(client, reason, request))
            except TMSError as exc:
                print(request.action, exc.category)
            except Exception:
                print(request.action, "verification_incomplete")
        print("Passed:", passed, "of 5. HTTP attempts:", client.request_count)
    return 0 if passed == 5 else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print("Sandbox verification unavailable")
        sys.exit(1)
