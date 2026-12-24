"""Same-origin, cookie-bound demo API. Never accept a shipment or tenant selector."""
import re
import secrets
from copy import copy
from hashlib import sha256
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.orm.exc import StaleDataError

from ..agents.orchestrator import Orchestrator
from ..agents.turns import lock_chat
from ..schemas.customer import ChangeLanguage, Chat, Revision, Session, Start, Turn
from ..services.customer import COMMANDS, TTL, current, snapshot, start_demo
from ..services.ingestion import IngestionService
from ..services.operations import OperationError


class PrivateRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def guarded(request):
            try:
                if request.method != "GET":
                    # A custom header requires preflight. CORS never permits cross-origin writes.
                    origin = request.headers.get("origin")
                    settings = request.app.state.settings
                    allowed = str(settings.frontend_url).rstrip("/")
                    if settings.production and (not allowed.startswith("https://") or origin != allowed):
                        raise HTTPException(403, "forbidden")
                    if (request.headers.get("x-rescuedesk") != "1"
                            or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
                            or (origin and origin not in (allowed, str(request.base_url).rstrip("/")))):
                        raise HTTPException(403, "forbidden")
                response = await handle(request)
            except RequestValidationError:
                response = JSONResponse({"detail": "invalid"}, 422)
            except HTTPException as exc:
                response = JSONResponse({"detail": exc.detail}, exc.status_code)
            except StaleDataError:
                response = JSONResponse({"detail": "stale"}, 409)
            except OperationError as exc:
                if exc.args == ("turn_limit",):
                    return JSONResponse({"detail": "limit"}, 429, headers={"Cache-Control": "no-store"})
                stale = exc.args == ("stale_turn",)
                response = JSONResponse({"detail": "stale" if stale else "unavailable"}, 409 if stale else 503)
            except Exception:
                response = JSONResponse({"detail": "unavailable"}, 503)
            response.headers["Cache-Control"] = "no-store"
            return response

        return guarded


router = APIRouter(prefix="/api/customer", tags=["Customer"], route_class=PrivateRoute)


def get_bot(request: Request):
    return Orchestrator(IngestionService(request.app.state.database.session_factory(), request.app.state.settings))


def browser(request: Request, response: Response):
    secure = request.app.state.settings.production or request.url.scheme == "https"
    name = "__Host-rescuedesk" if secure else "rescuedesk"
    token = request.cookies.get(name, "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        if request.url.path != "/api/customer/session":
            raise HTTPException(401, "expired")
        token = secrets.token_urlsafe(32)
    if request.url.path == "/api/customer/session" or request.url.path == "/api/customer/demo":
        response.set_cookie(name, token, httponly=True, secure=secure, samesite="strict",
                            path="/", max_age=int(TTL.total_seconds()))
    return sha256(token.encode()).digest()


def demo_bot(owner=Depends(browser), bot=Depends(get_bot)):
    scoped = copy(bot)
    scoped.workspace = owner
    return scoped


def authorized(bot, owner, revision=None):
    with bot.sessions() as db:
        demo = current(db, owner, bot.clock())
        if not demo or not demo.conversation_id:
            raise HTTPException(401, "expired")
        if revision and demo.request_id != revision.demo:
            raise HTTPException(409, "stale")
        return demo


@router.get("/session")
def session(owner=Depends(browser), bot=Depends(demo_bot)) -> Session:
    with bot.sessions() as db:
        demo = current(db, owner, bot.clock())
        if not demo:
            return Session(demo=None, state="empty")
        return Session(demo=demo.request_id, state="active" if demo.conversation_id else "uncertain")


@router.post("/demo")
def create(body: Start, owner=Depends(browser), bot=Depends(demo_bot)) -> Chat:
    start_demo(bot, owner, body)
    return snapshot(bot, authorized(bot, owner))


@router.get("/messages")
def history(owner=Depends(browser), bot=Depends(demo_bot)) -> Chat:
    return snapshot(bot, authorized(bot, owner))


@router.post("/messages")
def send(body: Turn, owner=Depends(browser), bot=Depends(demo_bot)) -> Chat:
    demo = authorized(bot, owner, body)
    text = body.text
    if body.choice:
        view = snapshot(bot, demo)
        if body.choice not in view.choices:
            if any(m.client_id == str(body.client_id) for m in view.messages):
                return view
            raise HTTPException(409, "stale")
        text = COMMANDS.get(body.choice, body.choice)
    bot.handle_message(demo.conversation_id, text, expected_version=body.version,
                       external_id=str(body.client_id), choice=body.choice)
    return snapshot(bot, demo)


@router.post("/language")
def language(body: ChangeLanguage, owner=Depends(browser), bot=Depends(demo_bot)) -> Chat:
    demo = authorized(bot, owner, body)
    with bot.sessions.begin() as db:
        _, chat, parcel = lock_chat(db, demo.conversation_id)
        if chat.version != body.version or (chat.proposed_action or "").startswith("run:"):
            raise HTTPException(409, "stale")
        if body.language not in bot._policy(db, parcel).languages:
            raise HTTPException(422, "invalid")
        chat.language = body.language
    return snapshot(bot, demo)


@router.post("/payment")
def payment(body: Revision, owner=Depends(browser), bot=Depends(demo_bot)) -> dict[str, str]:
    demo = authorized(bot, owner, body)
    view = snapshot(bot, demo)
    if not view.payment_available or body.version != view.version:
        raise HTTPException(409, "stale")
    with bot.sessions.begin() as db:
        _, _, parcel = lock_chat(db, demo.conversation_id)
        awb = parcel.awb
    key = bot.intake.identity.for_conversation(demo.conversation_id)
    with bot.intake.client_factory(settings=bot.settings, api_key=key) as client:
        details = client.get_shipment(awb)
    return {"url": verified_payment_url(details, bot.settings.payment_link_host)}


def verified_payment_url(details, trusted_host):
    """Check the current TMS state and exact allowlisted host without following the link."""
    url = details.payment_link.get_secret_value() if details.payment_link else ""
    parsed = urlsplit(url)
    if (details.payment_mode != "PREPAID_PENDING" or parsed.scheme != "https"
            or parsed.netloc != trusted_host or parsed.username
            or not re.fullmatch(r"[a-z0-9.-]+", parsed.netloc) or not url.isascii()
            or "\\" in url or any(c.isspace() for c in url)):
        raise HTTPException(503, "unavailable")
    return url
