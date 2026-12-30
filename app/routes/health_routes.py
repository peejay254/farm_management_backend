from flask import Blueprint

from app.database.db_helpers import fetch_one
from app.utils.responses import success, error

bp = Blueprint("health", __name__, url_prefix="/api/v1")


@bp.get("/health")
def health():
    """Public liveness/readiness probe. Reveals nothing beyond up/down."""
    try:
        fetch_one("SELECT 1 AS ok")
    except Exception:
        return error("Database unavailable", 503)
    return success({"status": "ok", "database": "ok"}, "Service is healthy")
