"""Explicit transaction boundaries for confirmed TMS actions. No network I/O in a transaction."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4, uuid5

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from ..integrations.tms.client import TMSClient
from ..integrations.tms.exceptions import (
    AuthenticationError, InvalidRequestError, NotFoundError, RateLimitError, TMSError,
    UncertainWrite,
)
from ..integrations.tms.writes import (
    ACTIONS, OptOutRequest, Prepaid, Reattempt, Write, reconciled, validate_action, validate_proposal,
)
from ..models import Conversation, Operation, OptOut, Shipment, Tenant, TimelineEvent
from .protection import PayloadProtection, ProtectionError


@dataclass(frozen=True)
class Case:
    tenant_id: UUID
    shipment_id: UUID
    conversation_id: UUID


class OperationError(Exception):
    """Fixed messages only. Do not include request or database details."""


def _utcnow():
    return datetime.now(UTC)


class OperationService:
    def __init__(self, sessions, client: TMSClient, settings, clock=_utcnow):
        self.sessions = sessions  # Database.new_session or a SQLAlchemy sessionmaker
        self.client = client
        self.settings = settings
        self.clock = clock

    @contextmanager
    def _transaction(self, existing=None):
        # Proposal and confirmation can share a transaction with the chat turn.
        # Dispatch always owns its transactions and runs after the turn commits.
        if existing is not None:
            yield existing
            return
        try:
            with self.sessions() as db, db.begin():
                yield db
        except SQLAlchemyError:
            raise OperationError("storage_unavailable") from None

    def _case(self, db, case):
        row = db.execute(
            select(Conversation, Shipment)
            .join(Shipment, Shipment.id == Conversation.shipment_id)
            .join(Tenant, Tenant.id == Shipment.tenant_id)
            .where(Conversation.id == case.conversation_id, Shipment.id == case.shipment_id,
                   Tenant.id == case.tenant_id, Tenant.tenant_code == self.client.tenant_code)
            .with_for_update(of=(Conversation, Shipment))
        ).one_or_none()
        if row is None:
            raise OperationError("ownership_mismatch")
        return row

    def _event(self, db, case, stage, op=None, request=None):
        summary = stage.replace("_", " ").capitalize()
        if op and op.action_type in ACTIONS:
            summary += " for " + op.action_type
        if isinstance(request, Reattempt):
            summary += f" on {request.date.isoformat()} ({request.slot} IST)"
        db.add(TimelineEvent(
            shipment_id=case.shipment_id, conversation_id=case.conversation_id,
            operation_id=op.id if op else None, event_type=stage,
            sanitized_summary=summary,
            attempt_no=op.attempt_count if op and op.attempt_count else None,
            occurred_at=self.clock(),
        ))

    def _context(self, case, awb, confirmation, action):
        return (f"{self.client.tenant_code}/{case.tenant_id}/{case.shipment_id}/"
                f"{case.conversation_id}/{awb}/{confirmation}/{action}")

    def _validate_shipment(self, db, parcel, request):
        if self._suppressed(db, parcel):
            raise InvalidRequestError()
        if isinstance(request, Prepaid) and parcel.payment_mode != "COD":
            raise InvalidRequestError()
        if db.scalar(select(Operation.id).where(
            Operation.shipment_id == parcel.id,
            Operation.status.in_(("pending", "processing", "pending_reconciliation")),
        )):
            raise InvalidRequestError()

    def _suppressed(self, db, parcel):
        return parcel.customer_fingerprint and db.scalar(select(OptOut.id).filter_by(
            tenant_id=parcel.tenant_id, customer_fingerprint=parcel.customer_fingerprint))

    def propose(self, case: Case, request: Write, *, transaction=None) -> UUID:
        """Save exactly the proposal that a trusted caller will present to the customer."""
        if isinstance(request, OptOutRequest):
            raise OperationError("use_stop")
        confirmation = uuid4()
        with self._transaction(transaction) as db:
            chat, parcel = self._case(db, case)
            if chat.owner != "agent" or chat.state in ("handed_off", "resolved"):
                raise OperationError("inactive_conversation")
            try:
                validate_proposal(request, self.clock())
                self._validate_shipment(db, parcel, request)
            except InvalidRequestError:
                self._event(db, case, "validation_rejected")
            else:
                context = self._context(case, parcel.awb, confirmation, request.action)
                chat.pending_payload_ciphertext = PayloadProtection(self.settings).seal(
                    context, request.model_dump_json().encode()
                )
                chat.pending_confirmation_id = confirmation
                chat.proposed_action = request.action
                chat.state = "awaiting_confirmation"
                return confirmation
        raise OperationError("validation_rejected")

    def _read(self, context, action, ciphertext):
        data = PayloadProtection(self.settings).open(context, ciphertext)
        try:
            return ACTIONS[action].model_validate_json(data)
        except (KeyError, ValueError):
            raise ProtectionError() from None

    def _insert(self, db, case, confirmation, request, ciphertext, key):
        op = Operation(
            shipment_id=case.shipment_id, conversation_id=case.conversation_id,
            action_type=request.action, confirmation_id=confirmation,
            idempotency_key=key, confirmed_payload_ciphertext=ciphertext,
        )
        try:
            with db.begin_nested():
                db.add(op)
                db.flush()
        except IntegrityError:
            # Never treat a collision on a different logical identity as success.
            existing = db.scalar(select(Operation).filter_by(
                conversation_id=case.conversation_id, confirmation_id=confirmation))
            if existing is None or existing.action_type != request.action:
                raise OperationError("identity_conflict") from None
            return existing.id
        if not isinstance(request, OptOutRequest):
            self._event(db, case, "confirmation_received", op, request)
        self._event(db, case, "operation_created", op)
        return op.id

    def confirm(self, case: Case, confirmation: UUID, request: Write, *, confirmed: bool,
                transaction=None) -> UUID:
        """Return only after the unique operation and its encrypted snapshot commit."""
        if isinstance(request, OptOutRequest):
            raise OperationError("use_stop")
        with self._transaction(transaction) as db:
            chat, parcel = self._case(db, case)
            prior = db.scalar(select(Operation).filter_by(
                conversation_id=chat.id, confirmation_id=confirmation))
            context = self._context(case, parcel.awb, confirmation, request.action)
            if prior:
                if (confirmed is not True or prior.action_type != request.action
                        or self._read(context + "/" + str(prior.idempotency_key),
                                      prior.action_type, prior.confirmed_payload_ciphertext) != request):
                    raise OperationError("confirmation_mismatch")
                return prior.id
            try:
                validate_action(request, self.clock(), confirmed=confirmed)
                self._validate_shipment(db, parcel, request)
                if (chat.owner != "agent" or chat.state != "awaiting_confirmation"
                        or chat.pending_confirmation_id != confirmation
                        or chat.proposed_action != request.action
                        or self._read(context, request.action, chat.pending_payload_ciphertext) != request):
                    raise InvalidRequestError()
            except InvalidRequestError:
                self._event(db, case, "validation_rejected")
            else:
                key = uuid4()
                sealed = PayloadProtection(self.settings).seal(
                    context + "/" + str(key), request.model_dump_json().encode()
                )
                op_id = self._insert(db, case, confirmation, request, sealed, key)
                chat.pending_confirmation_id = chat.pending_payload_ciphertext = None
                chat.proposed_action = None
                chat.state = "open"
                return op_id
        raise OperationError("validation_rejected")

    def suppressed(self, tenant_id: UUID, fingerprint: bytes) -> bool:
        with self._transaction() as db:
            self._check_identity(db, tenant_id, fingerprint)
            return db.scalar(select(OptOut.id).filter_by(
                tenant_id=tenant_id, customer_fingerprint=fingerprint)) is not None

    def _check_identity(self, db, tenant_id, fingerprint):
        if (not isinstance(fingerprint, bytes) or len(fingerprint) != 32
                or db.scalar(select(Tenant.tenant_code).where(Tenant.id == tenant_id))
                != self.client.tenant_code):
            raise OperationError("invalid_identity")

    def stop(self, case: Case, fingerprint: bytes, *, transaction=None) -> UUID:
        """Commit suppression first. The caller supplies a trusted protected identity."""
        with self._transaction(transaction) as db:
            self._check_identity(db, case.tenant_id, fingerprint)
            # Serialize STOP for the same tenant even across different shipments.
            db.scalar(select(Tenant.id).where(Tenant.id == case.tenant_id).with_for_update())
            chat, parcel = self._case(db, case)
            if parcel.customer_fingerprint and parcel.customer_fingerprint != fingerprint:
                raise OperationError("invalid_identity")
            record = db.scalar(select(OptOut).filter_by(
                tenant_id=case.tenant_id, customer_fingerprint=fingerprint))
            if record is None:
                record = OptOut(tenant_id=case.tenant_id, customer_fingerprint=fingerprint,
                                shipment_id=parcel.id, source="customer")
                db.add(record)
                db.flush()
            chat.state = "resolved"
            chat.resolution_outcome = "opt_out"
            chat.resolved_at = self.clock()
            chat.reminder_due_at = chat.pending_confirmation_id = None
            chat.pending_payload_ciphertext = chat.proposed_action = None
            self._event(db, case, "opt_out_recorded")
            identity = record.id

        # No sensitive payload is needed for STOP. The empty body is always fixed.
        with self._transaction(transaction) as db:
            chat, parcel = self._case(db, case)
            key = uuid5(identity, self._context(case, parcel.awb, identity, "opt_out"))
            return self._insert(db, case, identity, OptOutRequest(), None, key)

    def _operation(self, db, case, operation_id):
        op = db.scalar(select(Operation).filter_by(
            id=operation_id, shipment_id=case.shipment_id,
            conversation_id=case.conversation_id).with_for_update())
        if op is None:
            raise OperationError("ownership_mismatch")
        return op

    def _snapshot(self, case, awb, op):
        context = self._context(case, awb, op.confirmation_id, op.action_type)
        if op.action_type == "opt_out":
            if uuid5(op.confirmation_id, context) != op.idempotency_key:
                raise OperationError("identity_conflict")
            return OptOutRequest()
        return self._read(context + "/" + str(op.idempotency_key),
                          op.action_type, op.confirmed_payload_ciphertext)

    def pending_request(self, case, parcel, chat):
        context = self._context(case, parcel.awb, chat.pending_confirmation_id, chat.proposed_action)
        return self._read(context, chat.proposed_action, chat.pending_payload_ciphertext)

    def execute(self, case: Case, operation_id: UUID, *, recovering=False) -> str:
        """Claim by row lock. The attempt number fences workers with expired leases."""
        with self._transaction() as db:
            chat, parcel = self._case(db, case)
            op = self._operation(db, case, operation_id)
            if op.status in ("succeeded", "failed") or op.review_required:
                return op.status
            now = self.clock()
            if db.scalar(select(Operation.id).where(
                Operation.id == op.id, Operation.next_retry_at > now
            )):
                return op.status
            previous = op.status
            if recovering and op.attempt_count >= 5:
                op.review_required = True
                self._event(db, case, "human_review_required", op)
                return op.status
            awb, key = parcel.awb, op.idempotency_key
            request = self._snapshot(case, awb, op)
            if previous == "processing" and db.scalar(select(TimelineEvent.id).where(
                TimelineEvent.operation_id == op.id, TimelineEvent.event_type == "outcome_uncertain"
            )):
                previous = "pending_reconciliation"
            if (not isinstance(request, OptOutRequest)
                    and (chat.resolution_outcome == "opt_out" or self._suppressed(db, parcel))):
                if previous == "pending":
                    op.status, op.error_category, op.completed_at = "failed", "validation", now
                    self._event(db, case, "validation_rejected", op)
                    return op.status
                previous = "pending_reconciliation"
            op.status = "processing"
            op.attempt_count += 1
            generation = op.attempt_count
            op.next_retry_at = now + timedelta(minutes=6)
            if recovering:
                self._event(db, case, "recovery_attempted", op)

        def record(stage):
            with self._transaction() as db:
                active_chat, active_parcel = self._case(db, case)
                current = self._operation(db, case, operation_id)
                if current.status != "processing" or current.attempt_count != generation:
                    raise OperationError("lease_lost")
                if stage == "write_attempted":
                    if active_parcel.awb != awb:
                        raise InvalidRequestError()
                    if not isinstance(request, OptOutRequest):
                        if (active_chat.resolution_outcome == "opt_out" or active_chat.owner != "agent"
                                or (active_chat.first_contact_at and active_chat.handed_off_at
                                    and active_chat.proposed_action != "run:" + operation_id.hex)
                                or self._suppressed(db, active_parcel)):
                            raise InvalidRequestError()
                        validate_proposal(request, self.clock())
                self._event(db, case, stage, current)

        # All HTTP calls, rate-limit waits and retry sleeps occur outside transactions.
        status, error, stage = self._dispatch(awb, request, key, previous, record)
        with self._transaction() as db:
            chat, parcel = self._case(db, case)
            op = self._operation(db, case, operation_id)
            if op.status != "processing" or op.attempt_count != generation:
                return op.status
            op.status, op.error_category = status, error
            op.next_retry_at = None
            if status == "pending" and not (recovering and generation >= 5):
                op.next_retry_at = self.clock() + timedelta(minutes=2 ** min(generation - 1, 4))
                self._event(db, case, "recovery_scheduled", op)
            if recovering and status == "succeeded":
                self._event(db, case, "recovery_successful", op)
            if recovering and (status == "pending_reconciliation" or
                               (status == "pending" and generation >= 5)):
                op.review_required = True
                stage = "human_review_required"
            if status in ("succeeded", "failed"):
                op.completed_at = self.clock()
            if isinstance(request, OptOutRequest):
                record_row = db.get(OptOut, op.confirmation_id)
                if record_row and record_row.tenant_id == case.tenant_id:
                    record_row.sync_status = {
                        "succeeded": "synced", "pending": "pending",
                    }.get(status, "failed")
            self._event(db, case, stage, op)
            return status

    def _dispatch(self, awb, request, key, previous, record):
        before = None
        if previous != "pending_reconciliation":
            try:
                before = self.client.get_shipment(awb)
            except TMSError as exc:
                # Never submit against an unverified shipment. An expired lease
                # may already have sent the write, even if this GET failed.
                if previous != "pending":
                    record("outcome_uncertain")
                    return "pending_reconciliation", "unknown", "human_review_required"
                if isinstance(exc, AuthenticationError):
                    return "failed", "auth", "write_rejected"
                if isinstance(exc, (NotFoundError, InvalidRequestError)):
                    return "failed", "validation", "write_rejected"
                error = "rate_limit" if isinstance(exc, RateLimitError) else "network"
                return "pending", error, "retry_scheduled"
            # Shipment state may have changed while the customer was deciding.
            closed = before.status.upper() in {"DELIVERED", "CLOSED", "RTO_CONFIRMED", "RETURNED"}
            if (closed or before.opted_out) and not isinstance(request, OptOutRequest):
                if previous == "pending":
                    return "failed", "validation", "validation_rejected"
                record("outcome_uncertain")
                return "pending_reconciliation", "unknown", "human_review_required"
            if previous == "pending":
                if isinstance(request, Reattempt) and before.status.upper() == "REATTEMPT_SCHEDULED":
                    # An existing booking cannot be attributed to this new confirmation.
                    record("outcome_uncertain")
                    return "pending_reconciliation", "conflict", "human_review_required"
                if isinstance(request, Prepaid) and before.payment_mode != "COD":
                    return "failed", "validation", "validation_rejected"
            try:
                self.client.submit(awb, request, key, confirmed=True,
                                   now=self.clock(), on_event=record)
                return "succeeded", None, "write_succeeded"
            except (AuthenticationError, NotFoundError, InvalidRequestError) as exc:
                if previous == "pending":
                    error = "auth" if isinstance(exc, AuthenticationError) else "validation"
                    return "failed", error, "write_rejected"
            except RateLimitError:
                if previous == "pending":
                    return "pending", "rate_limit", "retry_scheduled"
            except UncertainWrite:
                pass
            except TMSError:
                if previous == "pending":
                    return "pending", "network", "retry_scheduled"
            record("outcome_uncertain")

        record("reconciliation_attempted")
        try:
            after = self.client.get_shipment(awb)
            if reconciled(request, before, after):
                return "succeeded", None, "reconciliation_succeeded"
        except TMSError:
            pass
        return "pending_reconciliation", "unknown", "human_review_required"
