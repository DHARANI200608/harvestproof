"""Open-Meteo rainfall cross-check (archive for past dates, forecast past_days for recent)."""

from datetime import date, datetime, timedelta, timezone
from typing import Optional

import requests

# Starting decision-support thresholds (not calibrated on local claim outcomes).
FLOOD_MIN_RAIN_7D_MM = 50.0
DROUGHT_MAX_RAIN_30D_MM = 25.0
RECENT_DAYS_CUTOFF = 5

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
OPEN_METEO_ATTRIBUTION = "Weather data by Open-Meteo.com"


def _fetch_daily_precip(
    latitude: float,
    longitude: float,
    start_day: date,
    end_day: date,
    today_day: date,
) -> tuple[Optional[dict[str, float]], str, Optional[str]]:
    """Fetch daily precipitation_sum (mm) between start_day and end_day inclusive."""
    days_ago = (today_day - end_day).days
    try:
        if days_ago <= RECENT_DAYS_CUTOFF:
            total_span = max(7, min(92, (today_day - start_day).days + 2))
            params = {
                "latitude": latitude,
                "longitude": longitude,
                "daily": "precipitation_sum",
                "past_days": total_span,
                "forecast_days": 1,
                "timezone": "Asia/Kolkata",
            }
            endpoint_used = "forecast"
            resp = requests.get(FORECAST_URL, params=params, timeout=10)
        else:
            params = {
                "latitude": latitude,
                "longitude": longitude,
                "start_date": start_day.isoformat(),
                "end_date": end_day.isoformat(),
                "daily": "precipitation_sum",
                "timezone": "Asia/Kolkata",
            }
            endpoint_used = "archive"
            resp = requests.get(ARCHIVE_URL, params=params, timeout=10)

        resp.raise_for_status()
        payload = resp.json()
        daily = payload.get("daily", {})
        dates = daily.get("time", [])
        values = daily.get("precipitation_sum", [])
        if not dates or not values:
            return None, endpoint_used, "No daily precipitation returned."

        precip_by_date: dict[str, float] = {}
        for day_str, val in zip(dates, values):
            if start_day.isoformat() <= day_str <= end_day.isoformat() and val is not None:
                precip_by_date[day_str] = float(val)
        return precip_by_date, endpoint_used, None
    except Exception as exc:
        return None, "error", f"Open-Meteo request failed ({type(exc).__name__})"


def check_weather_support(
    claimed_damage: str,
    event_date_str: str,
    latitude: Optional[float],
    longitude: Optional[float],
) -> dict:
    """Cross-check Open-Meteo rainfall against claimed Flood or Drought damage."""
    damage_norm = claimed_damage.strip().lower()
    if damage_norm == "pest":
        return {
            "status": "Not applicable",
            "rainfall_mm": None,
            "window_days": 0,
            "endpoint": "none",
            "note": "Rainfall cross-check is not applicable to Pest claims.",
            "attribution": OPEN_METEO_ATTRIBUTION,
        }

    if latitude is None or longitude is None or not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        return {
            "status": "Unavailable",
            "rainfall_mm": None,
            "window_days": 0,
            "endpoint": "none",
            "note": "Valid latitude and longitude are required for weather cross-check.",
            "attribution": OPEN_METEO_ATTRIBUTION,
        }

    try:
        end_day = datetime.strptime(event_date_str.strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return {
            "status": "Unavailable",
            "rainfall_mm": None,
            "window_days": 0,
            "endpoint": "none",
            "note": "Invalid event date format.",
            "attribution": OPEN_METEO_ATTRIBUTION,
        }

    today_ist = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=5, minutes=30))).date()
    if end_day > today_ist:
        return {
            "status": "Unavailable",
            "rainfall_mm": None,
            "window_days": 0,
            "endpoint": "none",
            "note": "Damage date is in the future; rainfall history unavailable.",
            "attribution": OPEN_METEO_ATTRIBUTION,
        }

    if damage_norm == "flood":
        window_days = 7
        start_day = end_day - timedelta(days=window_days - 1)
    elif damage_norm == "drought":
        window_days = 30
        start_day = end_day - timedelta(days=window_days - 1)
    else:
        return {
            "status": "Not applicable",
            "rainfall_mm": None,
            "window_days": 0,
            "endpoint": "none",
            "note": f"No rainfall rule defined for '{claimed_damage}'.",
            "attribution": OPEN_METEO_ATTRIBUTION,
        }

    precip_map, endpoint_used, err = _fetch_daily_precip(
        latitude=latitude,
        longitude=longitude,
        start_day=start_day,
        end_day=end_day,
        today_day=today_ist,
    )
    if err or precip_map is None or len(precip_map) == 0:
        return {
            "status": "Unavailable",
            "rainfall_mm": None,
            "window_days": window_days,
            "endpoint": endpoint_used,
            "note": f"Unavailable: {err or 'No precipitation values in range.'}",
            "attribution": OPEN_METEO_ATTRIBUTION,
        }

    total_rain = round(sum(precip_map.values()), 1)

    if damage_norm == "flood":
        if total_rain >= FLOOD_MIN_RAIN_7D_MM:
            status = "Supported"
            note = (
                f"7-day rain up to {end_day.isoformat()} was {total_rain:.1f} mm "
                f"(>= {FLOOD_MIN_RAIN_7D_MM:.0f} mm starting threshold via {endpoint_used})."
            )
        else:
            status = "Contradicted"
            note = (
                f"7-day rain up to {end_day.isoformat()} was only {total_rain:.1f} mm "
                f"(< {FLOOD_MIN_RAIN_7D_MM:.0f} mm starting threshold via {endpoint_used})."
            )
    else:
        if total_rain <= DROUGHT_MAX_RAIN_30D_MM:
            status = "Supported"
            note = (
                f"30-day rain up to {end_day.isoformat()} was {total_rain:.1f} mm "
                f"(<= {DROUGHT_MAX_RAIN_30D_MM:.0f} mm starting threshold via {endpoint_used})."
            )
        else:
            status = "Contradicted"
            note = (
                f"30-day rain up to {end_day.isoformat()} was {total_rain:.1f} mm "
                f"(> {DROUGHT_MAX_RAIN_30D_MM:.0f} mm starting threshold via {endpoint_used})."
            )

    return {
        "status": status,
        "rainfall_mm": total_rain,
        "window_days": window_days,
        "endpoint": endpoint_used,
        "note": note,
        "attribution": OPEN_METEO_ATTRIBUTION,
    }
