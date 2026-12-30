"""Small lookups used by several routes."""
from app.database.db_helpers import fetch_one
from app.utils.responses import ValidationError


def require_unit(code, field="unit", unit_type=None):
    """Verify a unit code exists (units_of_measure) and return it upper-cased."""
    code = str(code).upper()
    row = fetch_one("SELECT unit_type FROM units_of_measure WHERE unit_code = %s", (code,))
    if not row or (unit_type and row["unit_type"] != unit_type):
        raise ValidationError("Validation failed", [{"field": field, "message": "Unknown unit" + (f" (expected a {unit_type.lower()} unit)" if unit_type else "")}])
    return code


def vfail(field, message):
    """Raise a 422 for a single field."""
    raise ValidationError("Validation failed", [{"field": field, "message": message}])
