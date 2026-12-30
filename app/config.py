"""Application configuration. Every secret comes from environment variables (.env in development)."""
import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()

_PLACEHOLDERS = {"", "change-me", "change-me-too", "secret", "password"}


def _int(name, default):
    try:
        return int(os.getenv(name, default))
    except ValueError:
        raise RuntimeError(f"Environment variable {name} must be an integer")


def _bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def build_config(overrides=None):
    """Return a config dict. Read at call time so tests can change the environment first."""
    env = os.getenv("FLASK_ENV", "production").lower()
    max_upload_mb = _int("MAX_UPLOAD_MB", 5)
    cfg = {
        "ENV_NAME": env,
        "DEBUG": False,                       # never enabled from the environment
        "TESTING": False,
        "SECRET_KEY": os.getenv("SECRET_KEY", ""),
        "JSON_SORT_KEYS": False,

        # --- JWT ---
        "JWT_SECRET_KEY": os.getenv("JWT_SECRET_KEY", ""),
        "JWT_ALGORITHM": "HS256",
        "JWT_ACCESS_TTL": timedelta(minutes=_int("JWT_ACCESS_TTL_MINUTES", 30)),
        "JWT_REFRESH_TTL": timedelta(days=_int("JWT_REFRESH_TTL_DAYS", 7)),

        # --- Database (PyMySQL) ---
        "DB_HOST": os.getenv("DB_HOST", "localhost"),
        "DB_PORT": _int("DB_PORT", 3306),
        "DB_USER": os.getenv("DB_USER", ""),
        "DB_PASSWORD": os.getenv("DB_PASSWORD", ""),
        "DB_NAME": os.getenv("DB_NAME", "farm_management"),
        "DB_TIMEZONE": "+03:00",              # Africa/Nairobi (no DST)
        "APP_UTC_OFFSET_HOURS": 3,

        # --- Web ---
        "CORS_ORIGINS": [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()],
        "MAX_CONTENT_LENGTH": (max_upload_mb + 1) * 1024 * 1024,
        "TRUST_PROXY": _bool("TRUST_PROXY", False),   # set true only behind a reverse proxy you control

        # --- Uploads ---
        "UPLOAD_FOLDER": os.path.abspath(os.getenv("UPLOAD_FOLDER", "uploads")),
        "MAX_UPLOAD_MB": max_upload_mb,
        "ALLOWED_UPLOAD_EXT": {e.strip().lower() for e in os.getenv("ALLOWED_UPLOAD_EXT", "jpg,jpeg,png,webp,pdf").split(",")},

        # --- Security policy ---
        "PASSWORD_MIN_LENGTH": _int("PASSWORD_MIN_LENGTH", 8),
        "LOGIN_MAX_ATTEMPTS": _int("LOGIN_MAX_ATTEMPTS", 5),
        "LOGIN_LOCK_MINUTES": _int("LOGIN_LOCK_MINUTES", 15),
        "RATELIMIT_ENABLED": _bool("RATELIMIT_ENABLED", True),
        "RATELIMIT_STORAGE_URI": os.getenv("RATELIMIT_STORAGE_URI", "memory://"),
        "AUTH_RATE_LIMIT": os.getenv("AUTH_RATE_LIMIT", "10 per minute"),

        # --- Password reset / e-mail (optional: without MAIL_HOST nothing is sent; see services/notification_service.py) ---
        "PASSWORD_RESET_TTL_MINUTES": _int("PASSWORD_RESET_TTL_MINUTES", 60),
        "FRONTEND_RESET_URL": os.getenv("FRONTEND_RESET_URL", "http://localhost:3000/reset-password"),
        "MAIL_HOST": os.getenv("MAIL_HOST", ""),
        "MAIL_PORT": _int("MAIL_PORT", 587),
        "MAIL_USER": os.getenv("MAIL_USER", ""),
        "MAIL_PASSWORD": os.getenv("MAIL_PASSWORD", ""),
        "MAIL_FROM": os.getenv("MAIL_FROM", "no-reply@farm.local"),
        "MAIL_USE_TLS": _bool("MAIL_USE_TLS", True),

        # --- API ---
        "MAX_REPORT_ROWS": _int("MAX_REPORT_ROWS", 50000),
        "DEFAULT_PAGE_SIZE": _int("DEFAULT_PAGE_SIZE", 20),
        "MAX_PAGE_SIZE": _int("MAX_PAGE_SIZE", 100),
    }
    if overrides:
        cfg.update(overrides)
    return cfg


def validate_config(cfg):
    """Fail fast on unsafe configuration (skipped when TESTING)."""
    if cfg.get("TESTING"):
        return
    problems = []
    for key in ("SECRET_KEY", "JWT_SECRET_KEY"):
        v = cfg.get(key, "")
        if v in _PLACEHOLDERS or len(v) < 32:
            problems.append(f"{key} must be set to a random value of at least 32 characters")
    if cfg["JWT_SECRET_KEY"] and cfg["JWT_SECRET_KEY"] == cfg["SECRET_KEY"]:
        problems.append("JWT_SECRET_KEY must differ from SECRET_KEY")
    if not cfg["DB_USER"]:
        problems.append("DB_USER is not set")
    # if not cfg["DB_PASSWORD"]:
    #     problems.append("DB_PASSWORD is not set")
    if cfg["ENV_NAME"] == "production" and not cfg["CORS_ORIGINS"]:
        problems.append("CORS_ORIGINS must list the allowed frontend origin(s) in production")
    if problems:
        raise RuntimeError("Invalid configuration:\n - " + "\n - ".join(problems))
