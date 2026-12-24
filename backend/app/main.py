import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .api.health import router as health_router
from .api.customer import router as customer_router
from .api.ops import router as ops_router
from .core.config import ROOT, Settings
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
        redirect_slashes=not settings.production,
        openapi_url=None if settings.production else "/openapi.json",
        debug=False,
    )
    api.state.database = Database(settings)
    api.state.settings = settings

    # Catch route failures before the server can log exception text or request data.
    @api.middleware("http")
    async def safe_errors(request: Request, call_next):
        try:
            response = await call_next(request)
        except Exception:
            logger.error("Unhandled API request failure")
            response = JSONResponse(status_code=500, content={"detail": "Internal server error"})
        if settings.production:
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["X-Frame-Options"] = "DENY"
            if request.url.path.startswith("/api/"):
                response.headers["Cache-Control"] = "no-store"
        return response

    api.add_middleware(
        CORSMiddleware,
        allow_origins=[] if settings.production else [str(settings.frontend_url).rstrip("/")],
        allow_methods=["GET"],
    )
    api.include_router(health_router)
    api.include_router(customer_router)
    api.include_router(ops_router)
    if settings.eval_enabled:
        from .api.eval import register
        register(api)
    dist = ROOT / "frontend" / "dist"
    if (dist / "index.html").is_file():
        api.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @api.get("/", include_in_schema=False)
        @api.get("/chat", include_in_schema=False)
        @api.get("/ops", include_in_schema=False)
        def customer_app():
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

        for page in ("shipments", "conversations", "review", "analytics", "settings"):
            api.add_api_route("/ops/" + page, customer_app, methods=["GET"], include_in_schema=False)
    return api


# Uvicorn access logs include client addresses and query strings.
logging.getLogger("uvicorn.access").disabled = True
app = create_app(Settings())
