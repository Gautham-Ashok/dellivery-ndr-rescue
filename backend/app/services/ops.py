"""All list, detail and metric queries start with the same authorized NDR cohort."""
from datetime import datetime, time, timedelta

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy import case, func, select

from ..integrations.tms.writes import IST
from ..models import Conversation as C, Message, NDREvent as N, Operation as O, Shipment as S, Tenant
from ..schemas.ops import CaseRow, Overview, Page, Search
from .customer import demos, TTL


def cohort(scope, now, period):
    statement = (select(N.id, N.reason_code.label("reason"), N.attempted_at, N.ingested_at,
                        S.id.label("shipment"), S.brand, S.payment_mode.label("payment"), S.awb,
                        C.id.label("chat"), C.language, C.owner, C.state, C.resolution_outcome.label("outcome"),
                        C.first_contact_at, C.first_response_at, C.resolved_at, C.handed_off_at,
                        C.reminder_due_at, func.coalesce(C.last_activity_at, N.ingested_at).label("updated"))
                 .select_from(N).join(S, N.shipment_id == S.id).join(Tenant, S.tenant_id == Tenant.id)
                 .outerjoin(C, C.ndr_id == N.id).where(Tenant.tenant_code == scope.code, N.tenant_id == S.tenant_id))
    if scope.browser:
        statement = statement.join(demos, demos.c.conversation_id == C.id).where(
            demos.c.browser == scope.browser, demos.c.created > now - TTL)
    else:
        synthetic = select(C.shipment_id).join(demos, demos.c.conversation_id == C.id)
        statement = statement.where(S.id.not_in(synthetic))
    if period.start and period.end and period.end < period.start:
        raise HTTPException(422, "invalid")
    if period.start:
        statement = statement.where(N.attempted_at >= datetime.combine(period.start, time.min, IST))
    if period.end:
        statement = statement.where(N.attempted_at < datetime.combine(period.end, time.min, IST) + timedelta(days=1))
    return statement.cte("cohort")


def cases(base, now):
    b = base.c
    preview = (select(Message.masked_text).where(Message.conversation_id == b.chat)
               .order_by(Message.sequence_no.desc()).limit(1).correlate(base).scalar_subquery())
    # Keep unresolved writes visible even when a later opt-out has completed.
    priority = case((O.status == "pending_reconciliation", 0),
                    (O.status.in_(["processing", "pending"]), 1), else_=2)
    latest = (select(O.id).where(O.conversation_id == b.chat)
              .order_by(priority, O.created_at.desc(), O.id.desc()).limit(1).correlate(base).scalar_subquery())
    waiting = sa.and_(b.owner == "human", b.state != "resolved")
    overdue = sa.and_(b.reminder_due_at <= now, b.state != "resolved")
    stale = sa.and_(O.status.in_(["pending", "processing"]),
                    sa.or_(O.next_retry_at <= now, sa.and_(O.next_retry_at.is_(None),
                                                          O.created_at <= now - timedelta(minutes=6))))
    issue = case((O.status == "pending_reconciliation", "Reconciliation"),
                 (O.status == "failed", "Write failed"), (O.review_required, "Manual review"),
                 (stale, "Stale operation"),
                 (waiting, case((b.state == "handed_off", "Support requested"), else_="Human handling")),
                 (overdue, "Overdue outreach"))
    since = case((stale, func.coalesce(O.next_retry_at, O.created_at)),
                 (O.id.is_not(None) & (O.review_required | O.status.in_(["failed","pending_reconciliation"])), O.updated_at),
                 (waiting, b.handed_off_at), (overdue, b.reminder_due_at))
    return (select(base, preview.label("preview"), issue.label("issue"), since.label("since"),
                   O.status.label("operation"), O.error_category.label("error"))
            .select_from(base).outerjoin(O, O.id == latest).subquery())


def public(row):
    data = dict(row._mapping)
    data["reference"] = "•••• " + data["awb"][-4:] if len(data["awb"]) > 4 else "••••"
    if data["error"] not in ("auth", "validation", "network", "rate_limit", "unknown", "conflict", "timeout", "server", None):
        data["error"] = "service"
    return CaseRow.model_validate(data)


def listing(db, base, now, filters):
    rows = cases(base, now)
    r = rows.c
    q = select(rows)
    if filters.queue == "review":
        q = q.where(r.issue.is_not(None))
    if filters.queue == "conversations":
        q = q.where(r.chat.is_not(None))
    if filters.search:
        term = filters.search.removeprefix("•••• ").strip()
        if len(term) < 4:
            raise HTTPException(422, "search")
        q = q.where(func.lower(r.awb).endswith(term.lower(), autoescape=True))
    for key in ("brand", "payment", "reason", "language", "owner"):
        if value := getattr(filters, key):
            q = q.where(r[key] == value)
    if filters.status == "open":
        q = q.where(func.coalesce(r.state, "open") != "resolved")
    elif filters.status in ("waiting", "handling"):
        q = q.where(r.owner == "human", r.state == ("handed_off" if filters.status == "waiting" else "awaiting_reply"))
    elif filters.status:
        q = q.where(r.state == filters.status)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    order = {"recent": r.updated.desc(), "oldest": r.updated, "failure": r.attempted_at.desc()}
    q = q.order_by(order[filters.sort], r.id).offset((filters.page - 1) * filters.size).limit(filters.size)
    return Page(items=[public(row) for row in db.execute(q)], total=total)


def overview(db, base, now):
    b = base.c
    contacted = b.first_contact_at.is_not(None)
    resolved = (b.state == "resolved") & b.resolved_at.is_not(None) & b.outcome.is_not(None)
    human = (b.owner == "human") & (b.state != "resolved")
    def unique(column, condition):
        return func.count(sa.distinct(column)).filter(condition)
    total, contacts, replies, closed, chats, assisted, waiting, ever = db.execute(
        select(func.count(b.id), unique(b.shipment, contacted),
               unique(b.shipment, contacted & b.first_response_at.is_not(None)),
               func.count().filter(resolved), func.count(b.chat), func.count().filter(human),
               func.count().filter(human & (b.state == "handed_off")),
               func.count().filter(b.handed_off_at.is_not(None) | human))).one()
    writes = (select(b.shipment, O.action_type).join(O, O.conversation_id == b.chat)
              .where(O.status == "succeeded", O.action_type.in_(["reattempt", "prepaid", "address_update", "rto"]))
              .distinct().subquery())
    rescued = db.scalar(select(func.count(sa.distinct(writes.c.shipment))).where(
        writes.c.action_type != "rto", writes.c.shipment.in_(select(b.shipment).where(contacted))))
    if db.get_bind().dialect.name == "sqlite":
        seconds = (func.julianday(b.resolved_at) - func.julianday(b.attempted_at)) * 86400
    else:
        seconds = sa.extract("epoch", b.resolved_at - b.attempted_at)
    durations = select(seconds.label("seconds")).where(resolved, b.resolved_at >= b.attempted_at).subquery()
    n = db.scalar(select(func.count()).select_from(durations))
    median = None
    if n:
        middle = select(durations).order_by(durations.c.seconds).offset((n-1)//2).limit(2-n%2).subquery()
        median = round(float(db.scalar(select(func.avg(middle.c.seconds)))) / 60, 2)

    def groups(field):
        return dict(db.execute(select(field, func.count()).group_by(field)).all())
    # Never allocate global AI reservations to a tenant by time alone.
    calls, priced, total_cost = db.execute(select(
        func.count(Message.id), func.count(Message.cost_inr), func.sum(Message.cost_inr))
        .join(base, b.chat == Message.conversation_id).where(Message.model_name.is_not(None))).one()
    attributed = total_cost if calls and calls == priced else None
    return Overview(total=total, contacted=contacts, replied=replies, resolved=closed, rescued=rescued,
                    ai_calls=calls or None, ai_inr=attributed,
                    cost_per_rescue=attributed/rescued if rescued and attributed is not None else None,
                    human=assisted, waiting=waiting, ever_human=ever, chats=chats, median_minutes=median,
                    rescue_rate=round(100*rescued/contacts, 2) if contacts else None,
                    reasons=groups(b.reason), languages=groups(func.coalesce(b.language, "Unknown")),
                    outcomes=groups(case((resolved, b.outcome), else_="Unresolved")),
                    corrections=groups(writes.c.action_type),
                    attention=listing(db, base, now, Search(size=4, queue="review", sort="oldest")),
                    recent=listing(db, base, now, Search(size=6)))
