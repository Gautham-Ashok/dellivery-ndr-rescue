"""Synthetic transport and clock. No local secrets, live requests or real sleeps."""

import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from decimal import Decimal
from email.utils import formatdate
from threading import Barrier, Lock
from unittest.mock import patch

import httpx
import pytest
from pydantic import ValidationError

from backend.app.core.config import Settings
from backend.app.integrations.tms import TMSClient
from backend.app.integrations.tms.exceptions import (
    AuthenticationError, ConfigurationError, InvalidRequestError, InvalidResponseError,
    NotFoundError, PaginationError, RateLimitError, ServiceError, TransportError,
)
from backend.app.integrations.tms.rate_limiter import RateLimiter
from backend.app.integrations.tms.schemas import NDREvent
from scripts.verify_tms import verify


class Clock:
    def __init__(self):
        self.now = 0.0
        self.waits = []
        self.lock = Lock()

    def sleep(self, seconds):
        assert seconds > 0
        with self.lock:
            self.waits.append(seconds)
            self.now += seconds


def event(**changes):
    row = dict(
        awb="unit-awb", ndr_id="unit-event", brand="unit-brand", reason_code="TEST",
        attempt_no=1, attempted_at="2026-03-01T10:00:00+05:30", payment_mode="COD",
        cod_amount="15.10", customer={"name": "unit-name", "phone": "unit-phone",
                                     "preferred_language": None},
        address={"city": "unit-city", "pincode": "000001"},
        items=[{"name": "unit-product", "sku": "unit-sku", "qty": 1}],
    )
    return {**row, **changes}


def page(number=1, following=None, **changes):
    return dict(data=[event(ndr_id=f"unit-{number}")], total=3, per_page=50,
                page=number, next_page=following) | changes


def shipment():
    return event(status="open", opted_out=False, next_attempt=None, timeline=[
        dict(at="2026-01-02T00:00:00Z", event="test", detail="unit-private")
    ])


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def factory(clock, monkeypatch):
    for field in Settings.model_fields:
        monkeypatch.delenv(field.upper(), raising=False)
    limiter = RateLimiter(lambda: clock.now, clock.sleep)
    with ExitStack() as stack:
        def make(handler, **kwargs):
            kwargs.setdefault("settings", Settings(_env_file=None, tms_api_key="unit-dev"))
            return stack.enter_context(TMSClient(
                transport=httpx.MockTransport(handler), limiter=limiter, jitter=lambda: 0.4,
                wall_time=lambda: 1_800_000_000 + clock.now, **kwargs,
            ))
        yield make


def ok(request):
    return httpx.Response(200, json=page())


@pytest.mark.parametrize("total,issue", [
    (1, None), (51, None), (2017, None), (51, "duplicate"),
    (51, "changed_total"), (51, "loop"), (51, "short"),
])
def test_live_sampling_uses_reported_counts(factory, total, issue):
    def handler(request):
        params = request.url.params
        if "page" in params:
            number = int(params["page"])
            assert number in (1, 7)
            start = 0 if number == 1 else 50
            rows = [event(ndr_id=f"test-{i}") for i in range(start, min(start + 50, total))]
            following = (7 if number == 1 else 9) if start + len(rows) < total else None
            count = total
            if number == 7:
                if issue == "duplicate":
                    rows[0]["ndr_id"] = "test-0"
                if issue == "changed_total":
                    count += 1
                if issue == "loop":
                    following = 1
                if issue == "short":
                    rows.clear()
            data = page(number, following, total=count, data=rows)
        elif "awb" in params:
            data = event(status="open")
        elif "pincodes" in request.url.path:
            pin = request.url.path.split("/")[-1]
            data = dict(pincode=pin, valid=pin != "000000", serviceable=pin != "000000")
        else:
            data = shipment()
        return httpx.Response(200, json=data)

    assert verify(factory(handler)) is (issue is None)


@pytest.mark.parametrize("explicit", [True, False])
def test_authorization(factory, explicit):
    def handler(request):
        expected = "unit-other" if explicit else "unit-dev"
        assert request.method == "GET" and request.url.scheme == "https"
        assert request.headers["Authorization"] == "Bearer " + expected
        assert dict(request.url.params) == {"page": "1", "per_page": "50", "status": "open"}
        assert all(0 < value <= 8 for value in request.extensions["timeout"].values())
        return ok(request)
    client = factory(handler, **({"api_key": "unit-other"} if explicit else {}))
    result = client.list_ndr_events()
    assert result.data[0].customer.preferred_language is None
    assert result.data[0].cod_amount == Decimal("15.10")
    assert result.data[0].attempted_at.utcoffset() is not None


def test_missing_key(factory):
    with pytest.raises(ConfigurationError):
        factory(ok, settings=Settings(_env_file=None))


@pytest.mark.parametrize("value", [None, "", "  ", "unit\nbad"])
def test_explicit_invalid_key(factory, value):
    with pytest.raises(ConfigurationError):
        factory(ok, api_key=value)


def test_rejected_key_never_falls_back(factory):
    def reject(request):
        assert request.headers["Authorization"] == "Bearer unit-other"
        return httpx.Response(401)
    client = factory(reject, api_key="unit-other")
    with pytest.raises(AuthenticationError):
        client.list_ndr_events()
    assert client.request_count == 1


def test_reject_other_origin(factory):
    with pytest.raises(ConfigurationError):
        factory(ok, settings=Settings(_env_file=None, tms_base_url="https://other.invalid",
                                      tms_api_key="unit-dev"))


def test_redirect_not_followed(factory):
    client = factory(lambda _: httpx.Response(302, headers={"Location": "https://other.invalid"}))
    with pytest.raises(InvalidResponseError):
        client.list_ndr_events()
    assert client.request_count == 1


def test_lazy_nonsequential_pages(factory):
    calls = []

    def handler(request):
        number = int(request.url.params["page"])
        calls.append(number)
        return httpx.Response(200, json=page(number, {1: 7, 7: 4, 4: None}[number]))

    events = factory(handler).iter_ndr_events()
    assert not calls
    assert next(events).ndr_id == "unit-1"
    assert calls == [1]
    assert [row.ndr_id for row in events] == ["unit-7", "unit-4"]
    assert calls == [1, 7, 4]


def test_loop(factory):
    def handler(request):
        n = int(request.url.params["page"])
        return httpx.Response(200, json=page(n, 3 - n))
    client = factory(handler)
    with pytest.raises(PaginationError):
        list(client.iter_ndr_events())
    assert client.request_count == 2


def test_empty_feed_and_lookup(factory):
    client = factory(lambda _: httpx.Response(200, json=page(total=0, data=[])))
    assert list(client.iter_ndr_events()) == []
    with pytest.raises(NotFoundError):
        client.get_ndr_by_awb("unit-awb")


@pytest.mark.parametrize("payload", [event(), {"data": event()}, page(), [event()]])
def test_lookup_shapes(factory, payload):
    def handler(request):
        assert request.url.path == "/v1/ndr"
        assert dict(request.url.params) == {"awb": "unit-awb"}
        return httpx.Response(200, json=payload)
    assert factory(handler).get_ndr_by_awb("unit-awb").awb == "unit-awb"


def test_lookup_prefers_latest_open(factory):
    rows = [event(status="closed", attempted_at="2026-08-01T12:00:00Z"),
            event(status="open", ndr_id="older"),
            event(status="open", ndr_id="newest", attempted_at="2026-04-01T12:00:00Z")]
    client = factory(lambda _: httpx.Response(200, json=page(data=rows)))
    assert client.get_ndr_by_awb("unit-awb").ndr_id == "newest"


def test_mismatched_identifiers(factory):
    with pytest.raises(InvalidResponseError):
        factory(ok).get_ndr_by_awb("other")
    with pytest.raises(InvalidResponseError):
        factory(lambda _: httpx.Response(200, json=shipment())).get_shipment("other")


def test_shipment_timeline(factory):
    def handler(request):
        assert request.url.path == "/v1/shipments/unit-awb"
        return httpx.Response(200, json=shipment() | {"payment_mode": "PREPAID", "new": True})
    details = factory(handler).get_shipment("unit-awb")
    assert details.timeline[0].event == "test"
    assert details.payment_mode == "PREPAID" and not details.opted_out


@pytest.mark.parametrize("payload", [b"broken", b"{}", b'{"data":null}'])
def test_bad_success(factory, payload):
    client = factory(lambda _: httpx.Response(200, content=payload))
    with pytest.raises(InvalidResponseError):
        client.list_ndr_events()
    assert client.request_count == 1


def test_validation_and_representations(factory, caplog):
    caplog.set_level(logging.DEBUG)
    raw = event(attempted_at="unit-private")
    with pytest.raises(ValidationError) as validation:
        NDREvent.model_validate(raw)
    with pytest.raises(InvalidResponseError) as failure:
        factory(lambda _: httpx.Response(200, json=raw)).get_ndr_by_awb("unit-awb")
    client = factory(lambda _: httpx.Response(500, text="unit-body"))
    with pytest.raises(ServiceError) as service:
        client.get_shipment("unit-awb")
    row = factory(ok).get_ndr_by_awb("unit-awb")
    output = caplog.text + repr(client) + repr(row) + str(row.customer) + repr(row.address)
    for error in (validation.value, failure.value, service.value):
        output += str(error) + repr(error)
    assert "unit-" not in output


def test_reject_naive_timestamp():
    with pytest.raises(ValidationError):
        NDREvent.model_validate(event(attempted_at="2026-01-01T00:00:00"))


@pytest.mark.parametrize("code,error", [
    (400, InvalidRequestError), (401, AuthenticationError), (403, AuthenticationError),
    (404, NotFoundError), (422, InvalidRequestError),
])
def test_permanent_failures(factory, clock, code, error):
    client = factory(lambda _: httpx.Response(code))
    with pytest.raises(error):
        client.get_shipment("unit-awb")
    assert client.request_count == 1 and not clock.waits


@pytest.mark.parametrize("failure", [500, 503, "timeout", "connect"])
def test_transient_recovery(factory, clock, failure):
    def handler(request):
        if clock.waits:
            return ok(request)
        if failure == "timeout":
            raise httpx.ReadTimeout("unit-private")
        if failure == "connect":
            raise httpx.ConnectError("unit-private")
        return httpx.Response(failure)
    client = factory(handler)
    assert client.list_ndr_events().page == 1
    assert clock.waits == [0.6] and client.request_count == 2


def test_exhausted_and_retries_charged(factory, clock):
    client = factory(lambda _: httpx.Response(500))
    with pytest.raises(ServiceError):
        client.list_ndr_events()
    assert client.request_count == 5
    assert clock.waits == [0.6, 1.1, 2.1, 4.1]
    other = factory(ok)
    for _ in range(25):
        other.list_ndr_events()
    assert clock.now < 60
    other.list_ndr_events()
    assert clock.now == 60


def test_transport_exhaustion(factory):
    def handler(request):
        raise httpx.ReadError("unit-private")
    client = factory(handler)
    with pytest.raises(TransportError) as error:
        client.list_ndr_events()
    assert "unit-" not in str(error.value)
    assert client.request_count == 5


@pytest.mark.parametrize("header,delay", [
    ("8", 8), (formatdate(1_800_000_007, usegmt=True), 7), (None, 60), ("bad", 60),
])
def test_retry_after(factory, clock, header, delay):
    def handler(request):
        if clock.waits:
            return ok(request)
        return httpx.Response(429, headers={"Retry-After": header} if header else {})
    assert factory(handler).list_ndr_events().page == 1
    assert clock.waits == [delay]


def test_excessive_retry_after(factory, clock):
    client = factory(lambda _: httpx.Response(429, headers={"Retry-After": "600"}))
    with pytest.raises(RateLimitError):
        client.list_ndr_events()
    other = factory(ok)
    with pytest.raises(RateLimitError):
        other.list_ndr_events()
    assert other.request_count == 0 and client.request_count == 1 and not clock.waits


def test_shared_and_independent_windows(factory, clock):
    one, two = factory(ok), factory(ok)
    for _ in range(15):
        one.list_ndr_events()
    clock.now = 10
    for _ in range(15):
        two.list_ndr_events()
    factory(ok, api_key="unit-independent").list_ndr_events()
    assert not clock.waits
    two.list_ndr_events()
    assert clock.now == 60
    for _ in range(15):
        one.list_ndr_events()
    assert clock.now == 70


def test_concurrent_with_cleanup(clock):
    limiter = RateLimiter(lambda: clock.now, clock.sleep)
    barrier = Barrier(10)

    def run(_):
        barrier.wait(timeout=5)
        admitted = 0
        for _ in range(4):
            try:
                limiter.acquire(b"opaque", 1)
            except RateLimitError:
                continue
            admitted += 1
        return admitted

    with ThreadPoolExecutor(max_workers=10) as pool:
        assert sum(pool.map(run, range(10))) == 30
    assert not clock.waits
    assert len(limiter._requests[b"opaque"]) == 30
    clock.now += 61
    limiter.acquire(b"other", clock.now + 1)
    assert b"opaque" not in limiter._requests


@pytest.mark.parametrize("valid,serviceable,expected", [
    (True, True, True), (False, False, False), (True, False, False), (False, True, False),
])
def test_pincode_flags(factory, valid, serviceable, expected):
    def handler(request):
        assert request.url.path == "/v1/pincodes/000001"
        return httpx.Response(200, json=dict(pincode="000001", valid=valid, serviceable=serviceable))
    assert factory(handler).check_pincode("000001").can_deliver == expected


@pytest.mark.parametrize("bad", ["12345", "1234567", "00000a", "１２３４５６", 123456, "../bad"])
def test_local_validation(factory, bad):
    client = factory(ok)
    with pytest.raises(InvalidRequestError):
        client.check_pincode(bad)
    with pytest.raises(InvalidRequestError):
        client.get_shipment("../other")
    assert client.request_count == 0


def test_cli_opt_in(monkeypatch):
    from scripts import verify_tms

    monkeypatch.setattr("sys.argv", ["verify_tms"])
    with patch.object(verify_tms, "TMSClient") as constructor:
        assert verify_tms.main() == 2
        constructor.assert_not_called()


def test_deadline_includes_transport_time(factory, clock):
    def handler(request):
        clock.now += 89
        return httpx.Response(503, headers={"Retry-After": "3"})
    client = factory(handler)
    with pytest.raises(ServiceError):
        client.list_ndr_events()
    assert client.request_count == 1 and not clock.waits


def test_closed_client_cannot_send(factory):
    client = factory(ok)
    client.close()
    with pytest.raises(TransportError):
        client.list_ndr_events()
    assert client.request_count == 0


def test_untrusted_absolute_url_cannot_receive_key(factory):
    client = factory(ok)
    with pytest.raises(InvalidRequestError):
        client._get("https://elsewhere.invalid/v1/ndr")
    assert client.request_count == 0


def test_repeated_429_stops_before_exceeding_budget(factory, clock):
    client = factory(lambda _: httpx.Response(429))
    with pytest.raises(RateLimitError):
        client.list_ndr_events()
    assert client.request_count == 2
    assert clock.waits == [60]


def test_mismatched_pincode(factory):
    client = factory(lambda _: httpx.Response(
        200, json={"pincode": "000002", "valid": True, "serviceable": True}
    ))
    with pytest.raises(InvalidResponseError):
        client.check_pincode("000001")
