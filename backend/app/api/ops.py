"""Separate short-lived operator sessions. Clients cannot select a tenant."""
import secrets
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select

from ..agents.turns import clear, handoff, latest, lock_chat, save, suppressed
from ..core.identity import digest, tenant_code
from ..models import BrandConfig, Conversation, Message, Shipment, Tenant, TimelineEvent
from ..schemas.ops import Access, Brand, Detail, Entry, Login, Overview, Page, Period, Reply, Revision, Search
from ..services.desk import SUGGESTIONS, safe_phrase
from ..services.ingestion import policy_for, policy_name
from ..services.ops import cases, cohort, listing, overview, public
from ..services.protection import ProtectionError
from .customer import PrivateRoute, browser, get_bot

router = APIRouter(prefix="/api/ops", route_class=PrivateRoute, tags=["Operations"])


@dataclass
class Scope:
    code: str
    browser: bytes | None


def cookie(request):
    secure = request.url.scheme == "https" or request.app.state.settings.app_env.lower() in ("production", "prod")
    return ("__Host-ops" if secure else "ops"), secure


def context(bot, mode, owner):
    code = tenant_code(bot.settings, bot.intake.key().get_secret_value())
    if mode == "operator":
        key = bot.settings.ops_access_key
        if not key or len(key.get_secret_value()) < 32:
            raise HTTPException(403, "disabled")
        binding = digest(bot.settings, "ops", key.get_secret_value())
    else:
        binding = owner
    return Scope(code, owner), f"ops/{mode}/{code}/{binding.hex()}"


@router.post("/session")
def login(body: Login, request: Request, response: Response, bot=Depends(get_bot)) -> Access:
    owner = browser(request, response) if body.mode == "demo" else None
    _, domain = context(bot, body.mode, owner)
    if body.mode == "operator" and (not body.password or not secrets.compare_digest(
            body.password.get_secret_value().encode(), bot.settings.ops_access_key.get_secret_value().encode())):
        raise HTTPException(403, "denied")
    expiry = int((bot.clock() + timedelta(hours=2)).timestamp())
    token = bot.protection.seal(domain, str(expiry).encode()).decode()
    name, secure = cookie(request)
    response.set_cookie(name, body.mode + "." + token, secure=secure, httponly=True,
                        max_age=7200, samesite="strict", path="/")
    return Access(mode=body.mode)


@router.delete("/session")
def logout(request: Request, response: Response) -> Access:
    name, secure = cookie(request)
    response.delete_cookie(name, secure=secure, httponly=True, samesite="strict")
    return Access(mode="demo")


def authorize(request: Request, response: Response, bot=Depends(get_bot)):
    mode, _, token = request.cookies.get(cookie(request)[0], "").partition(".")
    if mode in ("operator", "demo"):
        owner = browser(request, response) if mode == "demo" else None
        scope, domain = context(bot, mode, owner)
        try:
            if int(bot.protection.open(domain, token.encode())) > bot.clock().timestamp():
                return scope
        except (ProtectionError, ValueError):
            pass
    raise HTTPException(401, "expired")


@router.get("/session")
def session(scope=Depends(authorize)) -> Access:
    return Access(mode="demo" if scope.browser else "operator")


@router.get("/overview")
def stats(filters: Period = Depends(), scope=Depends(authorize), bot=Depends(get_bot)) -> Overview:
    now = bot.clock()
    with bot.sessions() as db:
        return overview(db, cohort(scope, now, filters), now)


@router.post("/search")
def search(filters: Search, scope=Depends(authorize), bot=Depends(get_bot)) -> Page:
    now = bot.clock()
    with bot.sessions() as db:
        return listing(db, cohort(scope, now, filters), now, filters)


def find(db, scope, now, identifier):
    base = cohort(scope, now, Period())
    rows = cases(base, now)
    row = db.execute(select(rows).where(rows.c.id == identifier)).first()
    if not row:
        raise HTTPException(404, "missing")
    return row


# A fixed test clock or batched ingestion can give several stages the same instant.
STAGES = ("delivery_failed", "ndr_ingested", "ndr_received", "shipment_synchronized",
          "conversation_initialized", "first_outreach", "reminder_sent", "human_takeover",
          "customer_replied", "human_message", "human_release", "proposal_created",
          "confirmation_received", "operation_created", "write_attempted", "retry_scheduled",
          "outcome_uncertain", "reconciliation_attempted", "reconciliation_succeeded",
          "write_succeeded", "opt_out_recorded", "resolved")


def event_order(event):
    return event.at, STAGES.index(event.label) if event.label in STAGES else len(STAGES)-2


@router.get("/cases/{identifier}")
def detail(identifier: UUID, scope=Depends(authorize), bot=Depends(get_bot)) -> Detail:
    with bot.sessions() as db:
        row = find(db, scope, bot.clock(), identifier)
        chat = db.get(Conversation, row.chat) if row.chat else None
        parcel = db.get(Shipment, row.shipment)
        history = []
        timeline = [Entry(at=row.attempted_at, label="delivery_failed", detail=row.reason),
                    Entry(at=row.ingested_at, label="ndr_ingested")]
        blocked = True
        if chat:
            blocked = chat.state == "resolved" or suppressed(db, chat, parcel) or not latest(db, chat)
            history = [Entry(at=m.sent_at, label=m.sender, detail=m.masked_text)
                       for m in db.scalars(select(Message).filter_by(conversation_id=row.chat)
                                          .order_by(Message.sequence_no))]
            for label, stamp in (("first_outreach", chat.first_contact_at),
                                 ("customer_replied", chat.first_response_at),
                                 ("reminder_sent", chat.reminder_sent_at), ("resolved", chat.resolved_at)):
                if stamp:
                    timeline.append(Entry(at=stamp, label=label, detail=(row.outcome or "") if label=="resolved" else ""))
        for event in db.scalars(select(TimelineEvent).filter_by(shipment_id=row.shipment, conversation_id=row.chat)
                                .order_by(TimelineEvent.occurred_at, TimelineEvent.id)):
            timeline.append(Entry(at=event.occurred_at, label=event.event_type, detail=event.sanitized_summary))
        return Detail(**public(row).model_dump(), version=chat.version if chat else None, blocked=blocked,
                      history=history, timeline=sorted(timeline, key=event_order),
                      suggestions=SUGGESTIONS.get(row.language, SUGGESTIONS["en"]))


def control(bot, scope, identifier, body, action):
    with bot.sessions.begin() as db:
        now = bot.clock()
        row = find(db, scope, now, identifier)
        if not row.chat:
            raise HTTPException(409, "inactive")
        case, chat, parcel = lock_chat(db, row.chat)
        if (parcel.id != row.shipment or chat.ndr_id != row.id or chat.state == "resolved"
                or suppressed(db, chat, parcel) or not latest(db, chat)):
            raise HTTPException(409, "inactive")
        key = "human:" + str(body.client_id) if isinstance(body, Reply) else None
        if key and db.scalar(select(Message.id).filter_by(conversation_id=chat.id, external_message_id=key)):
            return
        if chat.version != body.version or (chat.proposed_action or "").startswith("run:"):
            raise HTTPException(409, "stale")
        if action == "takeover":
            if chat.owner == "human" and chat.state != "handed_off":
                raise HTTPException(409, "stale")
            handoff(chat, now)
            chat.state = "awaiting_reply"
        elif chat.owner != "human" or chat.state != "awaiting_reply":
            raise HTTPException(409, "takeover")
        elif action == "release":
            if row.operation in ("pending_reconciliation", "processing", "pending"):
                raise HTTPException(409, "review")
            clear(chat)
            chat.owner, chat.resolution_outcome = "agent", None
        else:
            if not safe_phrase(body.text):
                raise HTTPException(422, "unsafe")
            save(db, chat, "human", body.text, now, key)
        chat.version += 1
        chat.last_activity_at = now
        chat.reminder_due_at = None
        db.add(TimelineEvent(shipment_id=case.shipment_id, conversation_id=case.conversation_id,
                             event_type="human_" + action, occurred_at=now,
                             sanitized_summary={"takeover":"Operator joined and cleared pending proposals",
                                                "release":"Automation resumed without pending proposals",
                                                "message":"Operator sent a reply"}[action]))


@router.post("/cases/{identifier}/takeover")
def takeover(identifier: UUID, body: Revision, scope=Depends(authorize), bot=Depends(get_bot)) -> Detail:
    control(bot, scope, identifier, body, "takeover")
    return detail(identifier, scope, bot)


@router.post("/cases/{identifier}/release")
def release(identifier: UUID, body: Revision, scope=Depends(authorize), bot=Depends(get_bot)) -> Detail:
    control(bot, scope, identifier, body, "release")
    return detail(identifier, scope, bot)


@router.post("/cases/{identifier}/messages")
def send(identifier: UUID, body: Reply, scope=Depends(authorize), bot=Depends(get_bot)) -> Detail:
    control(bot, scope, identifier, body, "message")
    return detail(identifier, scope, bot)


@router.get("/brands")
def brands(scope=Depends(authorize), bot=Depends(get_bot)) -> list[str]:
    with bot.sessions() as db:
        base = cohort(scope, bot.clock(), Period())
        return list(db.scalars(select(base.c.brand).distinct().order_by(base.c.brand).limit(200)))


def brand_owner(db, scope, now, brand):
    base = cohort(scope, now, Period())
    if not db.scalar(select(base.c.id).where(base.c.brand == brand)):
        raise HTTPException(404, "missing")
    return db.scalar(select(Tenant.id).where(Tenant.tenant_code == scope.code))


@router.get("/policy")
def read_policy(brand: str, scope=Depends(authorize), bot=Depends(get_bot)) -> Brand:
    with bot.sessions() as db:
        tenant = brand_owner(db, scope, bot.clock(), brand)
        policy = policy_for(db, tenant, brand, bot.settings, pilot_chat=True, workspace=scope.browser)
        tone = policy.tone if policy.tone in ("warm","formal") else "neutral"
        return Brand(brand=brand, tone=tone, languages=list(policy.languages),
                     actions=sorted(policy.actions - {"opt_out"}), reminder=policy.reminder_minutes or 30)


@router.patch("/policy")
def update(body: Brand, scope=Depends(authorize), bot=Depends(get_bot)) -> Brand:
    with bot.sessions.begin() as db:
        tenant = brand_owner(db, scope, bot.clock(), body.brand)
        db.scalar(select(Tenant).filter_by(id=tenant).with_for_update())
        name = policy_name(body.brand, scope.browser)
        item = db.scalar(select(BrandConfig).filter_by(tenant_id=tenant, brand=name))
        if not item:
            item = BrandConfig(tenant_id=tenant, brand=name)
            db.add(item)
        item.tone = body.tone
        item.allowed_actions = sorted(set(body.actions) | {"opt_out"})
        item.supported_languages = list(dict.fromkeys(body.languages))
        item.reminder_delay_minutes = body.reminder
    return body
