"""Single-process, bounded polling and recovery. No threads start on import."""

import logging
from collections import deque
from threading import BoundedSemaphore, Event, Lock, Thread

from sqlalchemy import or_, select

from ..agents.orchestrator import Orchestrator
from ..agents.turns import Reminders

from ..core.identity import IdentityError, digest
from ..integrations.tms.exceptions import TMSError
from ..models import NDREvent, Operation, Shipment, Tenant, TimelineEvent
from .ingestion import IngestionService
from .operations import Case, OperationError, OperationService
from .protection import ProtectionError

logger = logging.getLogger(__name__)


class Workers:
    def __init__(self, intake: IngestionService):
        self.intake = intake
        self.settings = intake.settings
        self.sessions = intake.sessions
        self.stop = Event()
        # At most two background jobs can borrow from the three-connection pool.
        self.capacity = BoundedSemaphore(2)
        self.threads = []
        self.poll_lock = Lock()
        self.recovery_lock = Lock()
        self.pages = None
        self.queue = deque()
        self.poll_client = None

    def _fill(self, client):
        self.intake.identity.purge_expired()
        if self.pages is None:
            self.pages = client.iter_ndr_pages()
        try:
            page = next(self.pages)
        except StopIteration:
            self.pages = None
            return
        except TMSError:
            self.pages = None
            raise
        # One query per page. Already initialized NDRs need no detail calls.
        ids = {row.ndr_id for row in page.data}
        with self.sessions() as db:
            known = set(db.scalars(select(NDREvent.external_ndr_id)
                                   .join(Tenant, Tenant.id == NDREvent.tenant_id)
                                   .where(Tenant.tenant_code == client.tenant_code,
                                          NDREvent.processing_status == "processed",
                                          NDREvent.external_ndr_id.in_(ids))))
        for row in page.data:
            if row.ndr_id not in known:
                self.queue.append(row)
                known.add(row.ndr_id)
        if page.next_page is None:
            self.pages = None

    def poll(self):
        if not self.poll_lock.acquire(blocking=False):
            return 0
        try:
            key = self.intake.key()
            if self.poll_client is None:
                self.poll_client = self.intake.client_factory(
                    settings=self.settings, api_key=key, background=True)
            if not self.queue:
                self._fill(self.poll_client)
            count = 0
            for _ in range(min(len(self.queue), self.settings.poll_batch_size)):
                if self.stop.is_set():
                    break
                row = self.queue.popleft()
                try:
                    result = self.intake._ingest(self.poll_client, key, row)
                    count += int(result.created)
                except TMSError as exc:
                    if exc.category in ("not_found", "invalid_response", "invalid_request"):
                        continue
                    self.queue.appendleft(row)
                    raise
            return count
        finally:
            self.poll_lock.release()

    def _due(self):
        now = self.intake.clock()
        with self.sessions() as db:
            return db.execute(select(Shipment.tenant_id, Operation.shipment_id,
                                     Operation.conversation_id, Operation.id, Operation.attempt_count)
                              .join(Shipment, Shipment.id == Operation.shipment_id)
                              .where(Operation.status.in_(("pending", "processing", "pending_reconciliation")),
                                     Operation.review_required.is_(False),
                                     or_(Operation.next_retry_at.is_(None), Operation.next_retry_at <= now))
                              .order_by(Operation.created_at, Operation.id)
                              .limit(self.settings.recovery_batch_size)).all()

    def recover(self):
        if not self.recovery_lock.acquire(blocking=False):
            return 0
        try:
            self.intake.identity.purge_expired()
            count = 0
            for tenant, shipment, chat, identifier, generation in self._due():
                if self.stop.is_set():
                    break
                case = Case(tenant, shipment, chat)
                try:
                    key = self.intake.identity.credential(tenant, chat)
                    with self.intake.client_factory(settings=self.settings, api_key=key,
                                                    background=True) as client:
                        service = OperationService(self.sessions, client, self.settings, self.intake.clock)
                        service.execute(case, identifier, recovering=True)
                        Orchestrator(self.intake).finish(service, case, identifier)
                        count += 1
                except (IdentityError, ProtectionError):
                    # Never substitute the development key or race a newer lease.
                    with self.sessions.begin() as db:
                        op = db.scalar(select(Operation).filter_by(
                            id=identifier, conversation_id=chat, shipment_id=shipment,
                            attempt_count=generation, review_required=False).with_for_update())
                        if op and op.status not in ("failed", "succeeded"):
                            op.review_required = True
                            self._review(db, case, op)
                except OperationError:
                    logger.warning("Recovery deferred after operation error")
            return count
        finally:
            self.recovery_lock.release()

    def _review(self, db, case, op):
        db.add(TimelineEvent(shipment_id=case.shipment_id, conversation_id=case.conversation_id,
                             operation_id=op.id, event_type="human_review_required",
                             sanitized_summary="Protected credential or snapshot unavailable",
                             occurred_at=self.intake.clock()))

    def _loop(self, job, interval, first_delay):
        delay = first_delay
        while not self.stop.wait(delay):
            delay = interval
            try:
                with self.capacity:
                    if not self.stop.is_set():
                        job()
            except Exception:
                logger.warning("Background cycle incomplete")

    def start(self):
        if self.threads:
            return
        if self.settings.polling_enabled:
            self.intake.key()
        if self.settings.recovery_enabled:
            digest(self.settings, "configuration", "check")
        for enabled, job, interval in (
            (self.settings.reminders_enabled, Reminders(self.intake, self.stop).process,
             self.settings.reminder_interval_seconds),
            (self.settings.polling_enabled, self.poll, self.settings.poll_interval_seconds),
            (self.settings.recovery_enabled, self.recover, self.settings.recovery_interval_seconds),
        ):
            if enabled:
                # Resume overdue work within the first minute after a cold start.
                first_delay = interval if job == self.poll else min(60, interval)
                thread = Thread(target=self._loop, args=(job, interval, first_delay))
                thread.start()
                self.threads.append(thread)

    def close(self):
        self.stop.set()
        for thread in self.threads:
            thread.join()
        if self.poll_client:
            self.poll_client.close()
        self.queue.clear()
