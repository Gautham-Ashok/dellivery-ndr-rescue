import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api.health import router as health_router
from .core.config import Settings

logger = logging.getLogger(__name__)


def create_app(settings: Settings) -> FastAPI:
    api = FastAPI(
        title=settings.app_name,
        description="Liveness and API documentation for Dellivery NDR Rescue.",
        version=settings.app_version,
        debug=False,
    )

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
    return api


# Uvicorn access logs include client addresses and query strings.
logging.getLogger("uvicorn.access").disabled = True
app = create_app(Settings())
