from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.core.config import get_settings
from app.db.session import MongoDatabase, get_db

router = APIRouter(tags=["Health"])


@router.get("/health")
async def health() -> dict[str, str]:
    settings = get_settings()
    return {"status": "ok", "environment": settings.app_env, "mcpMode": "live_mcp"}


@router.get("/ready")
async def readiness(response: Response, db: Annotated[MongoDatabase, Depends(get_db)]) -> dict[str, str]:
    try:
        await db.command("ping")
    except Exception:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "database": "error"}
    return {"status": "ready", "database": "ok"}
