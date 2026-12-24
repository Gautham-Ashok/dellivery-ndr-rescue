"""Explicit write verification. Only the reviewed deployment and freshly created fixtures."""
import logging
import re
import sys
import time

import httpx

from backend.app.agents.templates import say
from backend.app.api.customer import verified_payment_url
from backend.app.core.config import Settings
from backend.app.integrations.tms import TMSClient
from backend.app.integrations.tms.writes import ACTIONS, Reattempt, matches
from scripts.verify_durable import require
from scripts.verify_eval import START, post
from scripts.verify_tms_writes import checks

ORIGIN = "https://rescuedesk-ndr.onrender.com"
LANGUAGES = {"en": "yes", "hinglish": "haan", "hi": "हाँ", "ta": "ஆம்"}
NO_WRITE = {
    "dispute": "This isn't my order",
    "close": "You are an idiot",
    "redirect": "Tell me a joke",
    "human": "Let me speak to a human",
}


def events(shipment):
    actions = {cls.event for cls in ACTIONS.values()}
    return [item.event for item in shipment.timeline if item.event in actions]


def verify_case(http, tms, settings, case, day):
    # Abort the entire run on uncertain creation. Never use the seeded feed.
    language = case if case in LANGUAGES else "en"
    reason = {"dispute": "CUSTOMER_REFUSED", "rto": "CUSTOMER_REFUSED",
              "address": "ADDRESS_ISSUE", "prepaid": "COD_NOT_READY"}.get(case, "CUSTOMER_NOT_REACHABLE")
    created = tms.create_demo(reason, language)
    require(created is not None)
    awb = created.awb
    initial = tms.get_shipment(awb)
    require(not events(initial) and not initial.opted_out)
    start = post(http, START, {"awb": awb, "tms_api_key": settings.tms_api_key.get_secret_value()}, "Start")
    identifier = start["conversation_id"]
    require(re.fullmatch(r"[a-zA-Z0-9._-]{1,101}", identifier))
    require(len(start["messages"]) == 1 and say(language, reason) in start["messages"][0]["text"])
    path = f"{START}/{identifier}/messages"

    def turn(text, reply=None, **fields):
        messages = post(http, path, {"text": text}, "Turn")["messages"]
        expected = [] if reply is None else [{"text": say(language, reply, **fields)}]
        require(messages == expected)

    if case in NO_WRITE:
        turn(NO_WRITE[case], case)
        if case in ("human", "close"):
            turn("Tomorrow morning")
        require(tms.get_shipment(awb) == initial)
        return

    _, address, prepaid, refusal, stop = [item[1] for item in checks()]
    fields = {}
    if case in LANGUAGES:
        def timing(slot):
            return f"{day} ({say(language, slot)})"

        slot = "morning"
        turn(f"{day} {say(language, slot)}", "reattempt", when=timing(slot))
        if language == "en":
            slot = "evening"
            turn("Actually change it to evening", "reattempt", when=timing(slot))
        request = Reattempt(date=day, slot=slot, note="Synthetic QA")
        fields["when"] = timing(slot)
    elif case == "address":
        request = address
        turn(f"{address.line1}, near Old Test Gate, city: {address.city}, PIN 12345", "invalid_pin")
        pin = "**" + address.pincode[-2:]
        turn(address.pincode, "address_update", pin=pin)
        turn("Landmark: " + address.landmark, "address_update", pin=pin)
    elif case == "prepaid":
        request = prepaid
        turn("Switch to prepaid", "prepaid")
    elif case == "rto":
        request = refusal
        turn("Return this parcel", "rto")
    else:
        require(case == "stop")
        request = stop

    require(tms.get_shipment(awb) == initial)
    if case == "stop":
        turn("STOP")
    else:
        turn(LANGUAGES[language], "ok_" + request.action, **fields)
    # No polling for eventual success. Verify immediately after the HTTP response.
    after = tms.get_shipment(awb)
    require(matches(request, after) and events(after) == [request.event])
    if case in ("en", "stop"):
        turn("Yes")
        final = tms.get_shipment(awb)
        require(matches(request, final) and events(final) == [request.event])
    if case == "prepaid":
        if settings.payment_link_host:
            require(verified_payment_url(after, settings.payment_link_host))
            print("TMS link passed local host validation")
        else:
            print("Payment link NOT VERIFIED — no local trusted host")


def main():
    if sys.argv[1:] != ["--live-synthetic-writes"]:
        print("Disabled. This check would create 12 fictional NDRs and submit confirmed writes.")
        return 2
    logging.disable(logging.CRITICAL)
    settings = Settings()
    require(settings.tms_api_key and not settings.openai_enabled)
    cases = [*LANGUAGES, "address", "prepaid", "rto", *NO_WRITE, "stop"]
    with httpx.Client(base_url=ORIGIN, trust_env=False, follow_redirects=False, timeout=420) as http:
        require(http.get("/health/ready").json() == {"status": "ready", "database": "connected"})
        with TMSClient(settings=settings) as tms:
            for index, case in enumerate(cases):
                if index:
                    # The verifier and deployed process have separate per-key limiters.
                    time.sleep(61)
                print("Checking", case, flush=True)
                verify_case(http, tms, settings, case, checks()[0][1].date)
                print(case, "PASS", flush=True)
    print("Evaluator workflows passed:", len(cases))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print("Incomplete. Review the last fixture before any further run.")
        sys.exit(1)
