import logging

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.qdrant import get_qdrant

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/health", tags=["health"])


@router.get("")
def health() -> dict:
    """Liveness: the API process is up."""
    return {"status": "ok"}


@router.get("/ready")
def ready(response: Response, db: Session = Depends(get_db)) -> dict:
    """Readiness: Postgres and Qdrant both answer."""
    checks: dict[str, str] = {}
    try:
        db.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception:
        logger.warning("Postgres check failed", exc_info=True)
        checks["postgres"] = "error"
    try:
        get_qdrant().get_collections()
        checks["qdrant"] = "ok"
    except Exception:
        logger.warning("Qdrant check failed", exc_info=True)
        checks["qdrant"] = "error"

    healthy = all(v == "ok" for v in checks.values())
    if not healthy:
        response.status_code = 503
    return {"status": "ok" if healthy else "degraded", **checks}