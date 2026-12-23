"""Opt-in competition API. The returned ID is a private bearer capability."""

import hmac
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from ..agents.orchestrator import Orchestrator
from ..core.identity import IdentityError, digest
from ..integrations.tms.exceptions import (
    AuthenticationError, InvalidRequestError, NotFoundError, RateLimitError, TMSError,
)
from ..schemas.eval import MessageRequest, StartRequest, StartResponse, TurnResponse
from ..services.ingestion import IngestionService
from ..services.operations import OperationError
from ..services.protection import ProtectionError

PREFIX = "/api/eval/conversations"
router = APIRouter(prefix=PREFIX, tags=["Evaluation"])


def get_orchestrator(request: Request) -> Orchestrator:
    try:
        sessions = request.app.state.database.session_factory()
    except ValueError:
        raise HTTPException(503, "service_unavailable") from None
    return Orchestrator(IngestionService(sessions, request.app.state.settings))


def public_id(bot: Orchestrator, identifier: str) -> str:
    signature = digest(bot.settings, "eval/conversation/v1", identifier).hex()
    return f"{identifier}.{signature}"


@router.post("", response_model=StartResponse)
def start(body: StartRequest, bot: Orchestrator = Depends(get_orchestrator)):
    result = bot.start_conversation(body.awb, body.tms_api_key)
    identifier = result["conversation_id"]
    if identifier is None:
        # Suppression prevented creation. Never issue a made-up conversation ID.
        raise HTTPException(409, "conversation_unavailable")
    return StartResponse(conversation_id=public_id(bot, identifier), messages=result["messages"])


@router.post("/{id}/messages", response_model=TurnResponse)
def message(body: MessageRequest, id: str = Path(max_length=101),
            bot: Orchestrator = Depends(get_orchestrator)):
    try:
        identifier = str(UUID(id.partition(".")[0]))
    except ValueError:
        raise HTTPException(422, "invalid_request") from None
    if not id.isascii() or not hmac.compare_digest(id, public_id(bot, identifier)):
        raise HTTPException(404, "conversation_not_found")
    return bot.handle_message(identifier, body.text)


async def safe_error(request: Request, exc: Exception):
    # Never serialize validation details, exception messages, paths or input values.
    status, category = 503, "service_unavailable"
    if isinstance(exc, (RequestValidationError, InvalidRequestError)):
        status, category = 422, "invalid_request"
    elif isinstance(exc, AuthenticationError):
        status, category = 401, "tms_authentication_failed"
    elif isinstance(exc, NotFoundError):
        status, category = 404, "shipment_not_found"
    elif isinstance(exc, RateLimitError):
        status, category = 429, "rate_limited"
    elif isinstance(exc, OperationError):
        if exc.args == ("unknown_conversation",):
            status, category = 404, "conversation_not_found"
        elif exc.args not in (("intake_storage",), ("storage_unavailable",)):
            status, category = 409, "conversation_unavailable"
    return JSONResponse({"detail": category}, status_code=status)


def register(api: FastAPI):
    api.include_router(router)
    for error in (RequestValidationError, TMSError, SQLAlchemyError, OperationError,
                  IdentityError, ProtectionError):
        api.add_exception_handler(error, safe_error)


# HTTPX's in-process client logs complete paths, including the private ID.
def outside_eval(record):
    return PREFIX not in record.getMessage()


logging.getLogger("httpx").addFilter(outside_eval)
logging.getLogger("httpx2").addFilter(outside_eval)
