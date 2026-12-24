"""Synchronous TMS client. Use from a worker thread in FastAPI."""

import json
import logging
import math
import random
import re
import time
from collections.abc import Iterator
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from hashlib import sha256
from threading import Lock
from uuid import UUID, uuid4

import httpx
from pydantic import SecretStr

from ...core.config import Settings
from ...core.identity import tenant_code
from .exceptions import (
    AuthenticationError, ConfigurationError, InvalidRequestError, InvalidResponseError,
    NotFoundError, PaginationError, RateLimitError, ServiceError, TransportError, UncertainWrite,
)
from .rate_limiter import RateLimiter, shared_limiter
from .schemas import NDREvent, NDRPage, PincodeResult, ShipmentDetails
from .writes import (
    AddressUpdate, OptOutRequest, Prepaid, RTO, Reattempt, Write, WriteResult,
    matches, validate_action,
)

ORIGIN = "https://d2fx6o52qv8n2b.cloudfront.net"
MAX_ATTEMPTS = 5
BUDGET = 90.0

class _UseSettings:
    """Distinguish omission from an explicitly supplied null key."""


_DEFAULT = _UseSettings()

# HTTPX normally logs the entire request URL, including AWBs and pincodes.
_in_tms = ContextVar("in_tms", default=False)


def _outside_tms(record):
    return not _in_tms.get()


for _name in ("httpx", "httpcore.connection", "httpcore.http11", "httpcore.http2"):
    logging.getLogger(_name).addFilter(_outside_tms)


def _retry_after(header: str | None, wall_time) -> float | None:
    if not header:
        return None
    value = header.strip()
    if re.fullmatch("[0-9]+", value):
        delay = float(value)
        # A nonsensically large delay must not trigger a retry or live forever.
        return delay if math.isfinite(delay) else BUDGET
    try:
        date = parsedate_to_datetime(value)
        if date.tzinfo is not None:
            return max(0.0, date.timestamp() - wall_time())
    except (ValueError, OverflowError, TypeError, OSError):
        pass
    return None


def _validate_awb(awb: str) -> None:
    if not isinstance(awb, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", awb):
        raise InvalidRequestError()


class TMSClient:
    def __init__(
        self, *, api_key: str | SecretStr | None | _UseSettings = _DEFAULT,
        settings: Settings | None = None, transport: httpx.BaseTransport | None = None,
        limiter: RateLimiter = shared_limiter, wall_time=time.time, jitter=random.random,
        background: bool = False,
    ):
        config = settings or Settings()
        if config.tms_base_url not in (ORIGIN, ORIGIN + "/"):
            raise ConfigurationError()
        # Omission alone permits use of the development credential.
        key = config.tms_api_key if api_key is _DEFAULT else api_key
        if isinstance(key, SecretStr):
            key = key.get_secret_value()
        if not isinstance(key, str) or not re.fullmatch(r"[!-~]+", key):
            raise ConfigurationError()

        self._token = sha256(key.encode()).digest()
        self._background = background
        # Legacy direct-client checks can run without Phase 5C configuration.
        self._tenant_code = (tenant_code(config, key) if config.identity_hmac_key
                             else "tms:" + self._token.hex())
        self._limiter = limiter
        self._wall_time = wall_time
        self._jitter = jitter
        self._count_lock = Lock()
        self.request_count = 0
        self._http = httpx.Client(
            base_url=ORIGIN, headers={"Authorization": f"Bearer {key}"},
            follow_redirects=False, trust_env=False, transport=transport,
        )

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self._http.close()

    def create_demo(self, reason, language="en"):
        """Creation is never retried, even after a lost response."""
        name = "Synthetic QA " + uuid4().hex
        body = json.dumps(dict(customer_name=name, language=language, reason_code=reason))
        deadline = self._limiter.clock() + BUDGET
        self._limiter.acquire(self._token, deadline)
        code, _, content = self._attempt("/v1/sandbox/ndr", None, deadline,
                                         body_bytes=body.encode(), key=uuid4())
        if code != 201:
            return None
        event = NDREvent.model_validate_json(content)
        if event.customer.name.get_secret_value() != name or event.reason_code != reason:
            return None
        _validate_awb(event.awb)
        return event

    @property
    def tenant_code(self) -> str:
        return self._tenant_code

    def _attempt(self, path, params, deadline, *, body_bytes=None, key=None):
        headers = {}
        method = "GET"
        if body_bytes is not None:
            if not isinstance(key, UUID) or not key.int or not path.startswith("/v1/"):
                raise InvalidRequestError()
            method = "POST"
            headers = {"Idempotency-Key": str(key), "Content-Type": "application/json"}
        remaining = deadline - self._limiter.clock()
        if remaining <= 0 or self._http.is_closed:
            raise TransportError()
        timeout = httpx.Timeout(
            connect=min(4, remaining), read=min(8, remaining),
            write=min(4, remaining), pool=min(3, remaining),
        )
        scope = _in_tms.set(True)
        try:
            with self._count_lock:
                self.request_count += 1
            with self._http.stream(method, path, params=params, timeout=timeout,
                                   headers=headers, content=body_bytes) as response:
                code = response.status_code
                if code != 200 and not (method == "POST" and code == 201):
                    return code, response.headers.get("Retry-After"), None
                body = bytearray()
                for chunk in response.iter_bytes():
                    if self._limiter.clock() >= deadline:
                        raise TransportError()
                    body.extend(chunk)
                    if len(body) > 4 * 1024 * 1024:
                        raise InvalidResponseError()
                return code, None, body
        finally:
            _in_tms.reset(scope)

    def _get(self, path, params=None):
        if not path.startswith("/v1/"):
            raise InvalidRequestError()
        if self._http.is_closed:
            raise TransportError()
        deadline = self._limiter.clock() + BUDGET
        for attempt in range(MAX_ATTEMPTS):
            self._limiter.acquire(self._token, deadline, background=self._background)
            retry_header = None
            try:
                code, retry_header, body = self._attempt(path, params, deadline)
                if self._limiter.clock() >= deadline:
                    raise TransportError()
            except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError):
                failure = TransportError()
            except httpx.DecodingError:
                raise InvalidResponseError() from None
            except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):
                raise TransportError() from None
            else:
                if code == 200:
                    try:
                        return json.loads(body, parse_float=Decimal)
                    except (ValueError, RecursionError, InvalidOperation):
                        raise InvalidResponseError() from None
                if code in (401, 403):
                    raise AuthenticationError()
                if code == 404:
                    raise NotFoundError()
                if code == 429:
                    failure = RateLimitError()
                elif 500 <= code < 600:
                    failure = ServiceError()
                elif 400 <= code < 500:
                    raise InvalidRequestError()
                else:
                    raise InvalidResponseError()

            delay = self._delay(attempt, retry_header, isinstance(failure, RateLimitError))
            if attempt + 1 == MAX_ATTEMPTS or self._limiter.clock() + delay >= deadline:
                raise failure
            self._limiter.wait(delay)

    def _delay(self, attempt, header, throttled):
        delay = 0.5 * 2**attempt + 0.25 * self._jitter()
        advised = _retry_after(header, self._wall_time)
        if throttled:
            delay = max(delay, 60 if advised is None else advised)
            self._limiter.defer(self._token, delay)
        return max(delay, advised or 0)

    def schedule_reattempt(self, awb, request: Reattempt, key: UUID, *, confirmed: bool,
                           now=None) -> WriteResult:
        if not isinstance(request, Reattempt):
            raise InvalidRequestError()
        return self.submit(awb, request, key, confirmed=confirmed, now=now)

    def update_address(self, awb, request: AddressUpdate, key: UUID, *, confirmed: bool) -> WriteResult:
        if not isinstance(request, AddressUpdate):
            raise InvalidRequestError()
        return self.submit(awb, request, key, confirmed=confirmed)

    def switch_to_prepaid(self, awb, key: UUID, *, confirmed: bool) -> WriteResult:
        return self.submit(awb, Prepaid(), key, confirmed=confirmed)

    def confirm_rto(self, awb, request: RTO, key: UUID, *, confirmed: bool) -> WriteResult:
        if not isinstance(request, RTO):
            raise InvalidRequestError()
        return self.submit(awb, request, key, confirmed=confirmed)

    def opt_out(self, awb, key: UUID) -> WriteResult:
        return self.submit(awb, OptOutRequest(), key, confirmed=False)

    def submit(self, awb: str, request: Write, key: UUID, *, confirmed: bool,
               now=None, on_event=None) -> WriteResult:
        """Only typed shipment actions can enter the POST retry loop."""
        _validate_awb(awb)
        if not isinstance(key, UUID) or not key.int:
            raise InvalidRequestError()
        validate_action(request, now or datetime.now(UTC), confirmed=confirmed)
        if isinstance(request, AddressUpdate) and not self.check_pincode(request.pincode).can_deliver:
            raise InvalidRequestError()

        path = f"/v1/shipments/{awb}/{request.endpoint}"
        payload = request.model_dump_json().encode()
        deadline = self._limiter.clock() + BUDGET
        uncertain = False
        for attempt in range(MAX_ATTEMPTS):
            try:
                self._limiter.acquire(self._token, deadline, background=self._background)
            except RateLimitError:
                if uncertain:
                    raise UncertainWrite() from None
                raise
            try:
                validate_action(request, now or datetime.now(UTC), confirmed=confirmed)
                if on_event:
                    on_event("write_attempted")
            except InvalidRequestError:
                if uncertain:
                    raise UncertainWrite() from None
                raise
            header = None
            throttled = False
            try:
                code, header, body = self._attempt(path, None, deadline, body_bytes=payload, key=key)
                if code in (200, 201):
                    result = WriteResult.model_validate_json(body)
                    if result.awb == awb and matches(request, result):
                        return result
                    uncertain = True
                elif code == 429:
                    throttled = True
                elif code >= 500 or code in (408, 409):
                    uncertain = True
                elif uncertain or not 400 <= code < 500:
                    raise UncertainWrite()
                elif code in (401, 403):
                    raise AuthenticationError()
                elif code == 404:
                    raise NotFoundError()
                else:
                    raise InvalidRequestError()
            except (httpx.HTTPError, ValueError, TransportError, InvalidResponseError):
                # A timeout or invalid acknowledgement may follow a committed write.
                uncertain = True

            delay = self._delay(attempt, header, throttled)
            if attempt + 1 == MAX_ATTEMPTS or self._limiter.clock() + delay >= deadline:
                break
            if on_event:
                on_event("retry_scheduled")
            self._limiter.wait(delay)
        if uncertain:
            raise UncertainWrite()
        raise RateLimitError()

    @staticmethod
    def _parse(model, payload):
        try:
            return model.model_validate(payload)
        except (ValueError, TypeError, InvalidOperation):
            pass
        # Raise outside the handler to avoid chaining a validation error with input data.
        raise InvalidResponseError()

    def list_ndr_events(self, status="open", page=1, per_page=50) -> NDRPage:
        if (status not in ("open", "closed") or type(page) is not int or page < 1
                or type(per_page) is not int or not 1 <= per_page <= 50):
            raise InvalidRequestError()
        raw = self._get("/v1/ndr", {"status": status, "page": page, "per_page": per_page})
        result = self._parse(NDRPage, raw)
        if result.page != page or len(result.data) > min(per_page, result.total):
            raise InvalidResponseError()
        return result

    def iter_ndr_pages(self, status="open") -> Iterator[NDRPage]:
        seen = set()
        page = 1
        while page is not None:
            if page in seen:
                raise PaginationError()
            seen.add(page)
            result = self.list_ndr_events(status, page)
            yield result
            page = result.next_page

    def iter_ndr_events(self, status="open") -> Iterator[NDREvent]:
        for page in self.iter_ndr_pages(status):
            yield from page.data

    def get_ndr_by_awb(self, awb: str) -> NDREvent:
        _validate_awb(awb)
        raw = self._get("/v1/ndr", {"awb": awb})
        # The observed lookup is wrapped in data. Also accept a single event.
        data = raw.get("data", raw) if isinstance(raw, dict) else raw
        if isinstance(data, dict):
            data = [data]
        if not isinstance(data, list):
            raise InvalidResponseError()
        if not data:
            raise NotFoundError()
        events = [self._parse(NDREvent, item) for item in data]
        matches = [event for event in events if event.awb == awb]
        if not matches:
            raise InvalidResponseError()
        return max(matches, key=lambda event: (
            (event.status or "").lower() == "open", event.attempted_at,
            event.attempt_no, event.ndr_id,
        ))

    def get_shipment(self, awb: str) -> ShipmentDetails:
        _validate_awb(awb)
        shipment = self._parse(ShipmentDetails, self._get(f"/v1/shipments/{awb}"))
        if shipment.awb != awb:
            raise InvalidResponseError()
        return shipment

    def check_pincode(self, pincode: str) -> PincodeResult:
        if not isinstance(pincode, str) or not re.fullmatch(r"[0-9]{6}", pincode):
            raise InvalidRequestError()
        result = self._parse(PincodeResult, self._get(f"/v1/pincodes/{pincode}"))
        if result.pincode != pincode:
            raise InvalidResponseError()
        return result
