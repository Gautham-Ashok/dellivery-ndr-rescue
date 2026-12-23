"""Independent shipment simulation. No scoring data enters this module."""
import json
import re
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from backend.app.agents.orchestrator import Orchestrator
from backend.app.core.config import Settings
from backend.app.db.base import Base
from backend.app.integrations.tms import TMSClient
from backend.app.integrations.tms.rate_limiter import RateLimiter
from backend.app.integrations.tms.writes import IST
from backend.app.services.ingestion import IngestionService
from .dataset import Scenario

REFERENCE = datetime(2026, 1, 5, 10, 0, tzinfo=IST)  # Monday
EVENTS = {"reattempt": "REATTEMPT_SCHEDULED", "address": "ADDRESS_UPDATED",
          "payment-mode": "PAYMENT_LINK_SENT", "rto": "RTO_CONFIRMED", "opt-out": "CUSTOMER_OPTED_OUT"}


def service_areas(path: Path):
    # Only the first two digits from a separate input, never conversation labels.
    with path.open("rb") as lines:
        codes = {json.loads(line)["address"]["pincode"] for line in lines}
    if not codes or any(not re.fullmatch(r"[1-9][0-9]{5}", code) for code in codes):
        raise ValueError("Invalid service area source")
    return frozenset(code[:2] for code in codes)


@contextmanager
def memory_db():
    engine = create_engine("sqlite://", hide_parameters=True)

    @event.listens_for(engine, "connect")
    def configure(conn, _):
        conn.create_function("octet_length", 1, len)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.isolation_level = None

    @event.listens_for(engine, "begin")
    def begin(conn):
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    try:
        Base.metadata.create_all(engine)
        yield sessionmaker(engine)
    finally:
        engine.dispose()


@dataclass(frozen=True, repr=False)
class Write:
    endpoint: str
    payload: dict
    key: str


class Sandbox:
    def __init__(self, scenario: Scenario, areas, reference=REFERENCE):
        self.now = reference
        self.key = uuid4().hex
        self.awb = "mock-" + uuid4().hex
        self.areas = areas
        self.attempts = []
        self.committed = {}
        self.lookups = []
        self.limiter = RateLimiter(lambda: self.now.timestamp(), self.advance)
        attempted = (reference - timedelta(minutes=10)).isoformat()
        self.details = dict(awb=self.awb, brand=scenario.brand, status="NDR", payment_mode="COD",
                            cod_amount=500, address={"city": scenario.city, "pincode": "000001"},
                            opted_out=False, payment_link=None, next_attempt=None,
                            timeline=[{"at": attempted, "event": "NDR_REPORTED"}])
        self.ndr = dict(self.details, status="open", ndr_id=uuid4().hex, reason_code=scenario.reason,
                        attempted_at=attempted, attempt_no=1, items=[],
                        customer=dict(phone="0" * 10, name="Synthetic", preferred_language=scenario.language))

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)

    def client(self, **kwargs):
        return TMSClient(**kwargs, transport=httpx.MockTransport(self.respond),
                         limiter=self.limiter, jitter=lambda: 0)

    def bot(self, sessions):
        settings = Settings(_env_file=None, tms_api_key=None, database_url=None, openai_api_key=None,
                            identity_hmac_key=uuid4().hex, payload_encryption_key=Fernet.generate_key().decode(),
                            reminder_delay_minutes=30, handoff_delay_minutes=60,
                            polling_enabled=False, recovery_enabled=False, reminders_enabled=False)
        return Orchestrator(IngestionService(sessions, settings, lambda: self.now, self.client))

    def serves(self, pin):
        return bool(re.fullmatch(r"[1-9][0-9]{5}", pin)) and pin[:2] in self.areas

    def respond(self, req):
        if req.headers.get("authorization") != "Bearer " + self.key:
            raise RuntimeError("Mock tenant mismatch")
        path = req.url.path
        shipment = "/v1/shipments/" + self.awb
        if req.method == "GET":
            if path == "/v1/ndr" and req.url.params.get("awb") == self.awb:
                return httpx.Response(200, json={"data": [self.ndr]})
            if path == shipment:
                return httpx.Response(200, json=self.details)
            if path.startswith("/v1/pincodes/"):
                pin = path.split("/")[-1]
                self.lookups.append((pin, self.serves(pin)))
                return httpx.Response(200, json=dict(pincode=pin, valid=bool(re.fullmatch("[0-9]{6}", pin)),
                                                     serviceable=self.serves(pin)))
        action = path.split("/")[-1]
        if req.method != "POST" or action not in EVENTS or path != shipment + "/" + action:
            raise RuntimeError("Unexpected mock route")
        body = json.loads(req.content)
        key = req.headers["Idempotency-Key"]
        write = Write(action, body, key)
        self.attempts.append(write)
        if key in self.committed:
            old, response = self.committed[key]
            return httpx.Response(200, content=response) if old == write else httpx.Response(409)
        if action == "reattempt":
            self.details.update(status=EVENTS[action], next_attempt={"date": body["date"], "slot": body["slot"]})
        elif action == "address":
            if not self.serves(body["pincode"]):
                return httpx.Response(422)
            self.details["address"] = body
        elif action == "payment-mode":
            if body.get("mode") != "prepaid" or self.details["payment_mode"] != "COD":
                return httpx.Response(422)
            self.details.update(payment_mode="PREPAID_PENDING", payment_link="https://example.invalid/mock")
        elif action == "rto":
            self.details["status"] = EVENTS[action]
        else:
            self.details["opted_out"] = True
        self.details["timeline"].append({"at": self.now.isoformat(), "event": EVENTS[action]})
        response = httpx.Response(200, json=self.details)
        self.committed[key] = write, response.content
        return response
