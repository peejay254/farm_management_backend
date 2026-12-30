"""Business time is Africa/Nairobi (UTC+3, no daylight saving) regardless of the server's own time zone.
The database session is set to +03:00 too, so Python-side date checks and SQL CURDATE()/NOW() always agree."""
from datetime import date, datetime, timedelta, timezone

NAIROBI = timezone(timedelta(hours=3))


def now():
    """Current Nairobi date-time (naive, like the DATETIME columns)."""
    return datetime.now(NAIROBI).replace(tzinfo=None)


def today():
    """Current Nairobi date."""
    return now().date()
