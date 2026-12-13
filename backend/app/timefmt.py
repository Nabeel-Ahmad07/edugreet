"""Dates in the institute's time zone (Asia/Karachi, UTC+5, no daylight saving) and one format for staff screens."""
from datetime import datetime, timedelta, timezone

PKT = timezone(timedelta(hours=5), "PKT")


def pk(dt: datetime | None, with_time: bool = True) -> str:
    """'13 Dec 2026, 3:25 AM' (or '13 Dec 2026'), in Pakistan time."""
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    t = dt.astimezone(PKT)
    day = f"{t.day} {t:%b %Y}"
    return f"{day}, {t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'}" if with_time else day
