import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .api.health import router as health_router
from .core.config import Settings
from .db.session import Database
from .services.ingestion import IngestionService
from .services.workers import Workers

logger = logging.getLogger(__name__)


def create_app(settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        workers = None
        try:
            if settings.polling_enabled or settings.recovery_enabled or settings.reminders_enabled:
                sessions = app.state.database.session_factory()
                workers = Workers(IngestionService(sessions, settings))
                workers.start()
            yield
        finally:
            if workers:
                await run_in_threadpool(workers.close)
            await run_in_threadpool(app.state.database.dispose)

    api = FastAPI(
        title=settings.app_name,
        description="API liveness and PostgreSQL readiness for Dellivery NDR Rescue.",
        version=settings.app_version,
        lifespan=lifespan,
        debug=False,
    )
    api.state.database = Database(settings)
    api.state.settings = settings

    # Catch route failures before the server can log exception text or request data.
    @api.middleware("http")
    async def safe_errors(request: Request, call_next):
        try:
            return await call_next(request)
        except Exception:
            logger.error("Unhandled API request failure")
            return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    api.add_middleware(
        CORSMiddleware,
        allow_origins=[str(settings.frontend_url).rstrip("/")],
        allow_methods=["GET"],
    )
    api.include_router(health_router)
    if settings.eval_enabled:
        from .api.eval import register
        register(api)
    return api


# Uvicorn access logs include client addresses and query strings.
logging.getLogger("uvicorn.access").disabled = True
app = create_app(Settings())
