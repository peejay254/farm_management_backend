"""Display helpers for messages."""
from decimal import Decimal


def fq(value):
    """Format a quantity/amount for a message: 100.000 -> '100', 1250.500 -> '1250.5' (never scientific notation)."""
    if value is None:
        return "0"
    d = value if isinstance(value, Decimal) else Decimal(str(value))
    s = format(d.normalize(), "f")
    return s
