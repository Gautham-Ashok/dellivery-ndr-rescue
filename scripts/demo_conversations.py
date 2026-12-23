"""Offline only. Synthetic TMS, temporary credentials, and a disposable SQLite database."""
import json
import sys
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from backend.app.agents.orchestrator import Orchestrator
from backend.app.agents.turns import Reminders
from backend.app.core.config import Settings
from backend.app.db.base import Base
from backend.app.integrations.tms import TMSClient
from backend.app.integrations.tms.rate_limiter import RateLimiter
from backend.app.models import Conversation
from backend.app.services.ingestion import IngestionService


class Demo:
    def __init__(self, sessions, reason="CUSTOMER_NOT_REACHABLE", language="en"):
        self.now = datetime(2026, 1, 1, 8, tzinfo=UTC)
        self.sessions = sessions
        self.reason, self.language = reason, language
        self.key = uuid4().hex
        self.settings = Settings(_env_file=None, identity_hmac_key=uuid4().hex, tms_api_key=self.key,
                                 payload_encryption_key=Fernet.generate_key().decode(),
                                 reminder_delay_minutes=30, handoff_delay_minutes=60)
        self.limiter = RateLimiter(lambda: self.now.timestamp(), self.advance)
        self.intake = IngestionService(sessions, self.settings, lambda: self.now, self.client)
        self.bot = Orchestrator(self.intake)
        self.writes = {}
        self.outage = False
        self.details = dict(awb="fiction", brand="Demo", status="NDR", opted_out=False,
                            payment_mode="COD", cod_amount=100, timeline=[], next_attempt=None,
                            payment_link=None, address=dict(city="Example", pincode="000001"))

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)

    def client(self, **kwargs):
        return TMSClient(**kwargs, transport=httpx.MockTransport(self.respond),
                         limiter=self.limiter, jitter=lambda: 0)

    def respond(self, request):
        action = request.url.path.split("/")[-1]
        if action == "ndr":
            row = dict(self.details, ndr_id="fiction-event", attempt_no=1,
                       attempted_at="2026-01-01T07:00:00Z", reason_code=self.reason, status="open",
                       items=[], customer=dict(name="Test", phone="0" * 10, preferred_language=self.language))
            return httpx.Response(200, json={"data": [row]})
        if "/pincodes/" in request.url.path:
            return httpx.Response(200, json=dict(pincode=action, valid=True, serviceable=action != "000000"))
        if request.method == "POST":
            if self.outage:
                return httpx.Response(500)
            key = request.headers["Idempotency-Key"]
            body = json.loads(request.content)
            if key not in self.writes:
                if action == "reattempt":
                    self.details.update(status="REATTEMPT_SCHEDULED", next_attempt=body)
                elif action == "payment-mode":
                    self.details.update(payment_mode="PREPAID_PENDING")
                elif action == "address":
                    self.details.update(address=body)
                elif action == "rto":
                    self.details.update(status="RTO_CONFIRMED")
                elif action == "opt-out":
                    self.details.update(opted_out=True)
                else:
                    raise AssertionError("Unknown write")
                self.writes[key] = (action, body)
        return httpx.Response(200, json=self.details)

    def start(self):
        result = self.bot.start_conversation("fiction", self.key)
        self.identifier = result["conversation_id"]
        return result

    def send(self, text):
        return self.bot.handle_message(self.identifier, text)

    def chat(self):
        from uuid import UUID
        with self.sessions() as db:
            return db.scalar(select(Conversation).filter_by(id=UUID(self.identifier)))


@contextmanager
def demo(*args):
    with TemporaryDirectory() as folder:
        engine = create_engine("sqlite:///" + str(Path(folder) / "demo.db"), hide_parameters=True)

        @event.listens_for(engine, "connect")
        def setup(conn, _):
            conn.isolation_level = None
            conn.create_function("octet_length", 1, len)
            conn.execute("PRAGMA foreign_keys=ON")

        @event.listens_for(engine, "begin")
        def begin(conn):
            conn.exec_driver_sql("BEGIN IMMEDIATE")

        try:
            Base.metadata.create_all(engine)
            yield Demo(sessionmaker(engine), *args)
        finally:
            engine.dispose()


def show(response):
    for message in response["messages"]:
        print("Bot:", message["text"])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cases = [
        ("CUSTOMER_NOT_REACHABLE", "en", ["Tomorrow", "Evening", "Yes"]),
        ("FUTURE_DELIVERY_REQUESTED", "hinglish", ["Kal subah", "Haan, lekin shaam", "Haan"]),
        ("COD_NOT_READY", "hi", ["ऑनलाइन भुगतान करना है", "हाँ"]),
        ("CUSTOMER_NOT_REACHABLE", "ta", ["நாளை காலை", "சரி"]),
        ("ADDRESS_ISSUE", "en", ["Flat 4 Demo Lane, near Test Gate, city: Example, 000000", "000001", "Yes"]),
        ("CUSTOMER_REFUSED", "en", ["I never ordered this", "Return it", "Yes"]),
        ("CUSTOMER_NOT_REACHABLE", "en", ["STOP"]),
        ("CUSTOMER_NOT_REACHABLE", "en", []),
    ]
    for reason, language, turns in cases:
        print("MOCK", reason, language)
        with demo(reason, language) as run:
            show(run.start())
            for turn in turns:
                print("Test:", turn)
                show(run.send(turn))
            if not turns:
                for seconds in (1800, 3600):
                    run.advance(seconds)
                    for result in Reminders(run.intake).process():
                        show(result)
            print("State:", run.chat().state, run.chat().resolution_outcome)
