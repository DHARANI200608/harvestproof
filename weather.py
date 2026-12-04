from datetime import date, datetime, timedelta

import requests

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

# starting thresholds in mm of rain, to be tuned later
FLOOD_MIN_7_DAYS = 50
DROUGHT_MAX_30_DAYS = 25


def get_daily_rain(latitude, longitude, event_date, days=30):
    """Daily rain (mm) for the given number of days up to and including event_date."""
    start_date = event_date - timedelta(days=days - 1)
    today = date.today()

    params = {
        "latitude": latitude,
        "longitude": longitude,
        "daily": "precipitation_sum",
        "timezone": "auto",
    }

    if (today - start_date).days <= 80:
        # recent dates: the forecast service also keeps the last days of real data
        url = FORECAST_URL
        params["past_days"] = max((today - start_date).days, 1)
        params["forecast_days"] = 1
    else:
        # older dates: the historical archive
        url = ARCHIVE_URL
        params["start_date"] = start_date.isoformat()
        params["end_date"] = event_date.isoformat()

    response = requests.get(url, params=params, timeout=15)
    response.raise_for_status()
    daily = response.json()["daily"]

    rain = {}
    for day, mm in zip(daily["time"], daily["precipitation_sum"]):
        day_date = datetime.strptime(day, "%Y-%m-%d").date()
        if start_date <= day_date <= event_date and mm is not None:
            rain[day_date] = mm
    return rain


def check_weather(claimed_damage, latitude, longitude, event_date):
    """Compares the claimed damage with real rainfall. Returns a dict with a status and a message."""
    try:
        rain = get_daily_rain(latitude, longitude, event_date, days=30)
    except Exception as e:
        return {
            "status": "Unavailable",
            "message": f"Weather data could not be fetched: {e}",
            "rain_7": None,
            "rain_30": None,
        }

    last_7 = [mm for day, mm in rain.items() if (event_date - day).days < 7]
    if len(rain) < 20 or len(last_7) < 5:
        return {
            "status": "Unavailable",
            "message": "Weather data for this date is incomplete.",
            "rain_7": None,
            "rain_30": None,
        }

    rain_7 = round(sum(last_7), 1)
    rain_30 = round(sum(rain.values()), 1)
    kind = claimed_damage.lower()

    if kind == "flood":
        if rain_7 >= FLOOD_MIN_7_DAYS:
            status = "Supports"
            message = f"Heavy rain recorded: {rain_7} mm in the 7 days before the event."
        else:
            status = "Contradicts"
            message = (
                f"Only {rain_7} mm of rain in the 7 days before the event, "
                "which is low for a flood claim."
            )
    elif kind == "drought":
        if rain_30 <= DROUGHT_MAX_30_DAYS:
            status = "Supports"
            message = f"Dry period recorded: only {rain_30} mm of rain in 30 days."
        else:
            status = "Contradicts"
            message = (
                f"{rain_30} mm of rain fell in the 30 days before the event, "
                "which is high for a drought claim."
            )
    else:
        status = "Not applicable"
        message = "Weather cannot confirm or deny this type of damage."

    return {"status": status, "message": message, "rain_7": rain_7, "rain_30": rain_30}