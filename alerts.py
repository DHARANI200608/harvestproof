"""Real-time in-app storm forecast alert and village cluster disaster alert."""

from datetime import datetime, timedelta, timezone
from typing import Optional

import requests

from database import get_config_value, get_connection
from weather import FORECAST_URL, OPEN_METEO_ATTRIBUTION

HEAVY_RAIN_ALERT_MM = 35.0
CLUSTER_WINDOW_DAYS = 3
VILLAGE_CLUSTER_THRESHOLD = 3


def get_storm_threshold_mm() -> float:
    """Read configurable storm_alert_rain_mm threshold from system_config."""
    raw = get_config_value("storm_alert_rain_mm", str(HEAVY_RAIN_ALERT_MM))
    try:
        return max(1.0, float(raw))
    except ValueError:
        return HEAVY_RAIN_ALERT_MM


def check_storm_alert(latitude: Optional[float], longitude: Optional[float]) -> dict:
    """Query Open-Meteo 3-day forecast for heavy rain near the farmer's field coordinates."""
    threshold_mm = get_storm_threshold_mm()
    if latitude is None or longitude is None or not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        return {
            "active": False,
            "available": False,
            "max_rain_mm": 0.0,
            "threshold_mm": threshold_mm,
            "peak_date": "",
            "attribution": OPEN_METEO_ATTRIBUTION,
        }

    try:
        resp = requests.get(
            FORECAST_URL,
            params={
                "latitude": latitude,
                "longitude": longitude,
                "daily": "precipitation_sum",
                "forecast_days": 3,
                "timezone": "Asia/Kolkata",
            },
            timeout=8,
        )
        resp.raise_for_status()
        daily = resp.json().get("daily", {})
        dates = daily.get("time", [])
        rains = daily.get("precipitation_sum", [])
        pairs = [(d, float(r)) for d, r in zip(dates, rains) if r is not None]
        if not pairs:
            return {
                "active": False,
                "available": False,
                "max_rain_mm": 0.0,
                "threshold_mm": threshold_mm,
                "peak_date": "",
                "attribution": OPEN_METEO_ATTRIBUTION,
            }

        peak_date, max_rain = max(pairs, key=lambda item: item[1])
        return {
            "active": max_rain >= threshold_mm,
            "available": True,
            "max_rain_mm": round(max_rain, 1),
            "threshold_mm": threshold_mm,
            "peak_date": peak_date,
            "attribution": OPEN_METEO_ATTRIBUTION,
        }
    except Exception:
        return {
            "active": False,
            "available": False,
            "max_rain_mm": 0.0,
            "threshold_mm": threshold_mm,
            "peak_date": "",
            "attribution": OPEN_METEO_ATTRIBUTION,
        }


def get_village_cluster_alerts(
    window_days: int = CLUSTER_WINDOW_DAYS,
    threshold: int = VILLAGE_CLUSTER_THRESHOLD,
) -> list[dict]:
    """Flag villages whose submitted claims within window_days reach threshold."""
    cutoff_dt = datetime.now(timezone.utc) - timedelta(days=window_days)
    cutoff_iso = cutoff_dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                village,
                COUNT(*) AS claim_count,
                AVG(latitude) AS avg_lat,
                AVG(longitude) AS avg_lon,
                MAX(created_at) AS latest_claim_at
            FROM claims
            WHERE created_at >= ?
            GROUP BY LOWER(TRIM(village))
            HAVING COUNT(*) >= ?
            ORDER BY claim_count DESC;
            """,
            (cutoff_iso, threshold),
        ).fetchall()

    return [
        {
            "village": row["village"],
            "claim_count": int(row["claim_count"]),
            "latitude": row["avg_lat"],
            "longitude": row["avg_lon"],
            "latest_claim_at": row["latest_claim_at"],
            "window_days": window_days,
        }
        for row in rows
    ]
