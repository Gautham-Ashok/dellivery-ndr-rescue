"""Synthetic TMS responses and temporary keys, with no external network calls."""

import json
import logging
from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from backend.app.core.config import Settings
from backend.app.integrations.tms import TMSClient
from backend.app.integrations.tms.exceptions import (
    AuthenticationError, InvalidRequestError, UncertainWrite,
)
from backend.app.integrations.tms.rate_limiter import RateLimiter
from backend.app.integrations.tms.writes import (
    AddressUpdate, Prepaid, RTO, Reattempt, validate_action,
)
from backend.app.services.protection import PayloadProtection, ProtectionError
from scripts import verify_tms_writes

NOW = datetime(2026, 1, 1, 10, tzinfo=UTC)  # Thursday
BOOK = Reattempt(date="2026-01-02", slot="morning", note="synthetic")
ADDRESS = dict(line1="Flat 12 Test Block", landmark="Test Gate", city="Example", pincode="000001")


def snapshot(**changes):
    return dict(awb="unit-awb", brand="test", status="NDR", payment_mode="COD",
                payment_link=None, opted_out=False, address={"city": "Example", "pincode": "000001"},
                next_attempt=None, cod_amount=10, timeline=[]) | changes


def booked():
    return snapshot(status="REATTEMPT_SCHEDULED", next_attempt={"date": "2026-01-02",
                    "slot": "morning"}, timeline=[dict(at=NOW.isoformat(), event=BOOK.event)])


class Clock:
    def __init__(self):
        self.elapsed = 0
        self.waits = []

    def wait(self, seconds):
        self.waits.append(seconds)
        self.elapsed += seconds

    def __call__(self):
        return NOW + timedelta(seconds=self.elapsed)


def mock_client(handler, clock, key="unit-key"):
    return TMSClient(settings=Settings(_env_file=None, tms_api_key=key),
                     limiter=RateLimiter(lambda: clock.elapsed, clock.wait),
                     transport=httpx.MockTransport(handler), jitter=lambda: 0)


@pytest.mark.parametrize("endpoint,payload,reply", [
    ("reattempt", {"date": "2026-01-02", "slot": "morning", "note": "synthetic"}, booked()),
    ("address", ADDRESS, snapshot(address=ADDRESS)),
    ("payment-mode", {"mode": "prepaid"},
     snapshot(payment_mode="PREPAID_PENDING", payment_link="synthetic-private-url")),
    ("rto", {"reason": "Customer confirmed refusal"}, snapshot(status="RTO_CONFIRMED")),
    ("opt-out", {}, snapshot(opted_out=True)),
])
def test_exact_contract(endpoint, payload, reply, caplog):
    caplog.set_level(logging.DEBUG)
    key = uuid4()
    calls = []

    def handle(request):
        calls.append(request.method)
        if request.method == "GET":
            assert request.url.path == "/v1/pincodes/000001"
            return httpx.Response(200, json=dict(pincode="000001", valid=True, serviceable=True))
        assert request.url.path == "/v1/shipments/unit-awb/" + endpoint
        assert request.headers["Authorization"] == "Bearer unit-key"
        assert request.headers["Idempotency-Key"] == str(key)
        assert json.loads(request.content) == payload
        return httpx.Response(200, json=reply)

    with mock_client(handle, Clock()) as client:
        methods = {
            "reattempt": lambda: client.schedule_reattempt("unit-awb", BOOK, key, confirmed=True, now=NOW),
            "address": lambda: client.update_address("unit-awb", AddressUpdate(**ADDRESS), key, confirmed=True),
            "payment-mode": lambda: client.switch_to_prepaid("unit-awb", key, confirmed=True),
            "rto": lambda: client.confirm_rto("unit-awb", RTO(**payload), key, confirmed=True),
            "opt-out": lambda: client.opt_out("unit-awb", key),
        }
        result = methods[endpoint]()
    assert calls == (["GET", "POST"] if endpoint == "address" else ["POST"])
    for private in ("unit-awb", "unit-key", "Test Block", "synthetic-private-url"):
        assert private not in caplog.text + repr(result)


@pytest.mark.parametrize("failure", [500, 429, "timeout", "malformed"])
def test_retry_preserves_identity_and_bytes(failure):
    calls = []
    clock = Clock()

    def handle(request):
        calls.append((request.url, request.headers["idempotency-key"], request.content))
        if len(calls) == 1:
            if failure == "timeout":
                raise httpx.ReadTimeout("private")
            if failure == "malformed":
                return httpx.Response(200, text="private")
            return httpx.Response(failure, headers={"Retry-After": "3"})
        return httpx.Response(200, json=booked())

    with mock_client(handle, clock) as client:
        client.schedule_reattempt("unit-awb", BOOK, uuid4(), confirmed=True, now=NOW)
    assert len(calls) == 2 and calls[0] == calls[1]
    assert clock.waits == ([3] if isinstance(failure, int) else [0.5])


@pytest.mark.parametrize("code,error", [(401, AuthenticationError), (403, AuthenticationError),
                                        (422, InvalidRequestError), (400, InvalidRequestError)])
def test_rejection(code, error):
    with mock_client(lambda _: httpx.Response(code), Clock()) as client:
        with pytest.raises(error):
            client.opt_out("unit-awb", uuid4())
        assert client.request_count == 1


@pytest.mark.parametrize("body", [b"bad", b"{}", json.dumps(snapshot()).encode()])
def test_invalid_success_uncertain(body):
    with mock_client(lambda _: httpx.Response(200, content=body), Clock()) as client:
        with pytest.raises(UncertainWrite):
            client.opt_out("unit-awb", uuid4())
        assert client.request_count == 5


def test_later_rejection_cannot_disprove_first_write():
    codes = iter([500, 422])
    with mock_client(lambda _: httpx.Response(next(codes)), Clock()) as client:
        with pytest.raises(UncertainWrite):
            client.opt_out("unit-awb", uuid4())


def test_address_must_be_serviceable():
    def handle(request):
        assert request.method == "GET"
        return httpx.Response(200, json=dict(pincode="000001", valid=True, serviceable=False))
    with mock_client(handle, Clock()) as client:
        with pytest.raises(InvalidRequestError):
            client.update_address("unit-awb", AddressUpdate(**ADDRESS), uuid4(), confirmed=True)
        assert client.request_count == 1


def test_local_rejections():
    with mock_client(lambda _: pytest.fail("Unexpected HTTP"), Clock()) as client:
        with pytest.raises(InvalidRequestError):
            client.opt_out("unit-awb", None)
        with pytest.raises(InvalidRequestError):
            client.confirm_rto("unit-awb", RTO(reason="Customer confirmed refusal"),
                               uuid4(), confirmed=False)
        with pytest.raises(ValidationError):
            Prepaid(mode="COD")
        with pytest.raises(ValidationError):
            RTO(reason="unrelated customer message")
        with pytest.raises(ValidationError):
            Reattempt(date="2026-01-02", slot="midnight", note="")


@pytest.mark.parametrize("overrides", [dict(line1="Some road"), dict(line1="12345"),
                                        dict(landmark=" "), dict(city=""), dict(pincode="12345")])
def test_invalid_address(overrides):
    with pytest.raises(ValidationError):
        AddressUpdate(**(ADDRESS | overrides))


@pytest.mark.parametrize("day", ["2025-12-31", "2026-01-04", "2026-01-05"])
def test_past_sunday_and_beyond_window(day):
    with pytest.raises(InvalidRequestError):
        validate_action(Reattempt(date=day, slot="morning", note=""), NOW, confirmed=True)


def test_three_days_and_ist_midnight():
    now = datetime(2026, 1, 5, 18, 29, tzinfo=UTC)
    today = Reattempt(date=date(2026, 1, 5), slot="morning", note="")
    validate_action(today, now, confirmed=True)
    validate_action(Reattempt(date="2026-01-08", slot="evening", note=""), now, confirmed=True)
    with pytest.raises(InvalidRequestError):
        validate_action(today, now + timedelta(minutes=1), confirmed=True)


def test_encryption(monkeypatch):
    monkeypatch.delenv("PAYLOAD_ENCRYPTION_KEY", raising=False)
    def cipher():
        return PayloadProtection(Settings(_env_file=None, payload_encryption_key=Fernet.generate_key().decode()))
    first = cipher()
    protected = first.seal("proposal", b"synthetic-private")
    assert b"synthetic-private" not in protected
    assert first.open("proposal", protected) == b"synthetic-private"
    with pytest.raises(ProtectionError):
        first.open("different", protected)
    with pytest.raises(ProtectionError):
        cipher().open("proposal", protected)
    for key in (None, "invalid"):
        with pytest.raises(ProtectionError):
            PayloadProtection(Settings(_env_file=None, payload_encryption_key=key))


def test_verifier_requires_consent(monkeypatch):
    monkeypatch.setattr("sys.argv", ["verify_tms_writes"])
    with patch.object(verify_tms_writes, "TMSClient") as client:
        assert verify_tms_writes.main() == 2
        client.assert_not_called()


def test_creation_is_never_retried():
    with mock_client(lambda _: httpx.Response(500), Clock()) as client:
        assert verify_tms_writes.create_once(client, "TEST") is None
        assert client.request_count == 1


def test_reject_unvalidated_copy():
    with pytest.raises(InvalidRequestError):
        validate_action(Prepaid().model_copy(update={"mode": "COD"}), NOW, confirmed=True)
