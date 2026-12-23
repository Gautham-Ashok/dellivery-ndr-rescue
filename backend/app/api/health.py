from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from ..db.session import Database, get_database
from ..schemas.health import HealthResponse, ReadyResponse, UnavailableResponse

router = APIRouter()


@router.get("/health", tags=["Health"])
async def health(request: Request) -> HealthResponse:
    """Report API liveness without contacting external services."""
    return HealthResponse(version=request.app.version)


@router.get(
    "/health/ready",
    tags=["Health"],
    response_model=ReadyResponse,
    responses={503: {"model": UnavailableResponse}},
)
def readiness(database: Database = Depends(get_database)) -> ReadyResponse | JSONResponse:
    """Run the blocking database probe in FastAPI's worker thread pool."""
    try:
        with database.session() as session:
            connected = session.scalar(text("SELECT 1")) == 1
    except Exception:
        # Both opening and closing a connection can fail with sensitive details.
        connected = False

    if not connected:
        return JSONResponse(status_code=503, content=UnavailableResponse().model_dump())
    return ReadyResponse()
