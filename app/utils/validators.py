"""Input validation. Define a schema per endpoint and call validate(data, schema).

    SCHEMA = {
      "farm_name": {"type": "str", "required": True, "max": 150},
      "total_acreage": {"type": "decimal", "min": 0, "places": 2},
      "status": {"type": "enum", "choices": ["ACTIVE", "INACTIVE"]},
    }
Only keys present in the schema are returned (unknown keys are ignored - no mass assignment).
"""
import re
import uuid as _uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from flask import request, current_app

from app.utils.responses import BadRequest, ValidationError

_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_PHONE = re.compile(r"^\+?[0-9]{9,15}$")
_USERNAME = re.compile(r"^[A-Za-z0-9_.\-]{3,50}$")
_MISSING = object()


def get_json_body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise BadRequest("Request body must be a JSON object")
    return data


def validate(data, schema, partial=False):
    """Validate + normalise. partial=True (PUT/PATCH) makes 'required' apply only to keys that are sent."""
    errors, clean = [], {}
    for field, rule in schema.items():
        raw = data.get(field, _MISSING)
        if raw is _MISSING:
            if rule.get("required") and not partial:
                errors.append({"field": field, "message": "This field is required"})
            elif "default" in rule and not partial:
                clean[field] = rule["default"]
            continue
        if rule.get("type") == "uuid_list" and raw in ([], None):
            clean[field] = []
            continue
        if isinstance(raw, str) and rule.get("strip", True):     # passwords use "strip": False
            raw = raw.strip()
        if raw is None or raw == "":
            if rule.get("required"):
                errors.append({"field": field, "message": "This field cannot be empty"})
            else:
                clean[field] = None
            continue
        try:
            clean[field] = _convert(raw, rule)
        except ValueError as e:
            errors.append({"field": field, "message": str(e)})
    if errors:
        raise ValidationError("Validation failed", errors)
    return clean


def _convert(v, rule):
    t = rule.get("type", "str")
    if t in ("str", "email", "phone", "username"):
        if not isinstance(v, str):
            raise ValueError("Must be text")
        if t == "email":
            v = v.lower()
            if not _EMAIL.match(v):
                raise ValueError("Must be a valid email address")
        elif t == "phone":
            v = v.replace(" ", "").replace("-", "")
            if not _PHONE.match(v):
                raise ValueError("Must be a valid phone number, e.g. +254712345678")
        elif t == "username" and not _USERNAME.match(v):
            raise ValueError("Use 3-50 letters, digits, dot, dash or underscore")
        if "min" in rule and len(v) < rule["min"]:
            raise ValueError(f"Must be at least {rule['min']} characters")
        if len(v) > rule.get("max", 255):
            raise ValueError(f"Must be at most {rule.get('max', 255)} characters")
        return v
    if t == "int":
        if isinstance(v, bool):
            raise ValueError("Must be a whole number")
        try:
            n = int(v)
        except (TypeError, ValueError):
            raise ValueError("Must be a whole number")
        _range(n, rule)
        return n
    if t == "decimal":
        if isinstance(v, bool):
            raise ValueError("Must be a number")
        try:
            d = Decimal(str(v))
        except InvalidOperation:
            raise ValueError("Must be a number")
        if not d.is_finite():
            raise ValueError("Must be a finite number")
        places = rule.get("places")
        if places is not None and -d.as_tuple().exponent > places:
            raise ValueError(f"At most {places} decimal places allowed")
        _range(d, rule)
        return d
    if t == "bool":
        if isinstance(v, bool):
            return v
        if str(v).lower() in ("true", "1"):
            return True
        if str(v).lower() in ("false", "0"):
            return False
        raise ValueError("Must be true or false")
    if t == "date":
        try:
            return date.fromisoformat(str(v))
        except ValueError:
            raise ValueError("Must be a date in YYYY-MM-DD format")
    if t == "datetime":
        try:
            return datetime.fromisoformat(str(v).replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            raise ValueError("Must be an ISO date-time, e.g. 2026-12-15T08:30:00")
    if t == "uuid":
        try:
            return str(_uuid.UUID(str(v)))
        except ValueError:
            raise ValueError("Must be a valid UUID")
    if t == "uuid_list":
        if not isinstance(v, list) or len(v) > rule.get("max", 50):
            raise ValueError("Must be a list of identifiers")
        out = []
        for item in v:
            try:
                out.append(str(_uuid.UUID(str(item))))
            except ValueError:
                raise ValueError("Every item must be a valid UUID")
        return list(dict.fromkeys(out))
    if t == "enum":
        s = str(v).strip().upper() if rule.get("upper", True) else str(v).strip()
        if s not in rule["choices"]:
            raise ValueError("Must be one of: " + ", ".join(rule["choices"]))
        return s
    raise ValueError(f"Unsupported rule type {t}")


def _range(n, rule):
    if "min" in rule and n < rule["min"]:
        raise ValueError(f"Must be at least {rule['min']}")
    if "max" in rule and n > rule["max"]:
        raise ValueError(f"Must be at most {rule['max']}")
    if rule.get("gt") is not None and n <= rule["gt"]:
        raise ValueError(f"Must be greater than {rule['gt']}")


def validate_password(password, username=None, email=None):
    """Password policy: length, upper, lower, digit; must not contain the username / email name."""
    errors = []
    min_len = current_app.config["PASSWORD_MIN_LENGTH"]
    if not isinstance(password, str) or len(password) < min_len:
        errors.append(f"Must be at least {min_len} characters")
    elif len(password) > 128:
        errors.append("Must be at most 128 characters")
    else:
        if not re.search(r"[a-z]", password):
            errors.append("Must contain a lowercase letter")
        if not re.search(r"[A-Z]", password):
            errors.append("Must contain an uppercase letter")
        if not re.search(r"\d", password):
            errors.append("Must contain a digit")
        for token in (username, (email or "").split("@")[0]):
            if token and len(token) >= 3 and token.lower() in password.lower():
                errors.append("Must not contain your username or email name")
                break
    if errors:
        raise ValidationError("Password does not meet the policy", [{"field": "password", "message": m} for m in errors])
    return password


def validate_uuid_arg(value, name="id"):
    try:
        return str(_uuid.UUID(str(value)))
    except ValueError:
        raise BadRequest(f"{name} is not a valid identifier")


def parse_date_arg(name, required=False):
    """Read ?name=YYYY-MM-DD from the query string."""
    v = request.args.get(name)
    if not v:
        if required:
            raise BadRequest(f"Query parameter '{name}' is required")
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise BadRequest(f"Query parameter '{name}' must be YYYY-MM-DD")


def parse_enum_arg(name, choices):
    """Read ?name=VALUE from the query string and check it against `choices` (case-insensitive)."""
    v = request.args.get(name, "").strip().upper()
    if v not in choices:
        raise BadRequest(f"Query parameter '{name}' must be one of: {', '.join(choices)}")
    return v
