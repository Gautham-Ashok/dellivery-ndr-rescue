from fastapi import APIRouter, Request

from ..schemas.health import HealthResponse

router = APIRouter()


@router.get("/health", tags=["Health"])
async def health(request: Request) -> HealthResponse:
    """Report API liveness without contacting external services."""
    return HealthResponse(version=request.app.version)
