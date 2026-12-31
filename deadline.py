"""UTC/IST time conversion and 72-hour PMFBY reporting window checks."""

from datetime import datetime, time, timedelta, timezone
from typing import Optional

IST = timezone(timedelta(hours=5, minutes=30))
REPORTING_WINDOW_HOURS = 72.0
URGENT_REMAINING_HOURS = 24.0


def utc_now_iso() -> str:
    """Return current UTC timestamp as an ISO-8601 string ending in Z."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_utc(timestamp_str: Optional[str]) -> Optional[datetime]:
    """Parse a stored UTC ISO timestamp into a timezone-aware UTC datetime."""
    if not timestamp_str:
        return None
    cleaned = timestamp_str.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_ist(timestamp_str: Optional[str]) -> str:
    """Convert a stored UTC ISO timestamp into India Standard Time (IST) display text."""
    dt = parse_utc(timestamp_str)
    if dt is None:
        return timestamp_str or "N/A"
    return dt.astimezone(IST).strftime("%Y-%m-%d %H:%M IST")


def _parse_event_datetime_utc(event_date_str: str, event_time_str: Optional[str] = None) -> tuple[datetime, bool]:
    """Build a UTC datetime from IST damage date (and optional HH:MM time)."""
    parsed_date = datetime.strptime(event_date_str.strip()[:10], "%Y-%m-%d").date()
    has_time = bool(event_time_str and event_time_str.strip())
    if has_time:
        parsed_time = datetime.strptime(event_time_str.strip()[:5], "%H:%M").time()
    else:
        parsed_time = time(0, 0)
    local_dt = datetime.combine(parsed_date, parsed_time, tzinfo=IST)
    return local_dt.astimezone(timezone.utc), has_time


def evaluate_deadline(
    event_date_str: str,
    reference_utc_str: Optional[str] = None,
    event_time_str: Optional[str] = None,
) -> dict:
    """Evaluate the 72-hour reporting window from damage event to submission or now."""
    try:
        event_utc, has_time = _parse_event_datetime_utc(event_date_str, event_time_str)
    except ValueError:
        return {
            "hours_elapsed": 0.0,
            "hours_remaining": REPORTING_WINDOW_HOURS,
            "status": "On time",
            "banner_color": "orange",
            "granularity_note": "Invalid event date format; unable to compute 72-hour window accurately.",
            "is_date_only": True,
        }

    ref_utc = parse_utc(reference_utc_str) if reference_utc_str else datetime.now(timezone.utc)
    if ref_utc is None:
        ref_utc = datetime.now(timezone.utc)

    hours_elapsed = (ref_utc - event_utc).total_seconds() / 3600.0
    hours_remaining = REPORTING_WINDOW_HOURS - hours_elapsed

    if hours_elapsed > REPORTING_WINDOW_HOURS:
        status = "Late"
        banner_color = "red"
    elif hours_remaining <= URGENT_REMAINING_HOURS:
        status = "On time"
        banner_color = "orange"
    else:
        status = "On time"
        banner_color = "green"

    if has_time:
        granularity_note = "Calculated using reported damage date and time (IST)."
    else:
        granularity_note = (
            "Only a date was collected; the 72-hour count is calculated by day "
            "(starting 00:00 IST on the damage date)."
        )

    return {
        "hours_elapsed": round(hours_elapsed, 2),
        "hours_remaining": round(hours_remaining, 2),
        "status": status,
        "banner_color": banner_color,
        "granularity_note": granularity_note,
        "is_date_only": not has_time,
    }
