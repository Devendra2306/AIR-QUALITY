"""External air-quality feeds and bounded, per-city caching."""

import logging
import math
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from time import monotonic

import httpx
from dotenv import dotenv_values


CITIES = {
    "New Delhi": (28.6139, 77.2090),
    "Mumbai": (19.0760, 72.8777),
    "Bengaluru": (12.9716, 77.5946),
    "Hyderabad": (17.3850, 78.4867),
    "Kolkata": (22.5726, 88.3639),
    "Chennai": (13.0827, 80.2707),
    "Ahmedabad": (23.0225, 72.5714),
}

METRICS = {
    "us_aqi": ("US AQI", ""),
    "pm2_5": ("PM2.5", "µg/m³"),
    "pm10": ("PM10", "µg/m³"),
    "nitrogen_dioxide": ("NO₂", "µg/m³"),
    "ozone": ("O₃", "µg/m³"),
    "sulphur_dioxide": ("SO₂", "µg/m³"),
    "carbon_monoxide": ("CO", "µg/m³"),
}

STATION_POLLUTANTS = {
    "pm25": "PM2.5", "pm10": "PM10", "no2": "NO₂", "o3": "O₃", "so2": "SO₂", "co": "CO",
}

REFRESH_SECONDS = 600
RETRY_SECONDS = 120
STALE_SECONDS = 6 * 60 * 60
TIMEOUT = httpx.Timeout(6.0, connect=3.0)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FeedResult:
    data: dict | None
    fetched_at: datetime | None = None
    stale: bool = False


@dataclass
class CacheEntry:
    lock: Lock
    result: FeedResult = FeedResult(None)
    expires_at: float = 0
    discard_at: float = 0


class CityFeed:
    def __init__(self, fetch):
        self.fetch = fetch
        self.entries = {city: CacheEntry(Lock()) for city in CITIES}

    def get(self, city):
        """Share successful reads and stale fallback across browser sessions."""
        entry = self.entries[city]
        with entry.lock:
            now = monotonic()
            if now < entry.expires_at:
                return entry.result

            try:
                data = self.fetch(city)
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                logger.warning("Air quality feed %s failed for %s (%s)", self.fetch.__name__, city, type(exc).__name__)
                now = monotonic()
                entry.expires_at = now + RETRY_SECONDS
                if entry.discard_at > now and entry.result.data is not None:
                    entry.result = FeedResult(entry.result.data, entry.result.fetched_at, stale=True)
                    entry.expires_at = min(entry.expires_at, entry.discard_at)
                else:
                    entry.result = FeedResult(None)
                return entry.result

            now = monotonic()
            entry.result = FeedResult(data, datetime.now(timezone.utc))
            entry.expires_at = now + REFRESH_SECONDS
            entry.discard_at = now + STALE_SECONDS
            return entry.result


def numeric_value(value):
    if isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
        return value
    return None


def fetch_forecast(city):
    latitude, longitude = CITIES[city]
    variables = ",".join(METRICS)
    response = httpx.get(
        "https://air-quality-api.open-meteo.com/v1/air-quality",
        params={
            "latitude": latitude, "longitude": longitude, "timezone": "Asia/Kolkata",
            "current": variables, "hourly": variables, "past_days": 3, "forecast_days": 3,
        },
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    current = payload["current"]
    current_time = datetime.fromisoformat(current["time"]).isoformat(timespec="minutes")
    hourly = payload["hourly"]
    times = [datetime.fromisoformat(value).isoformat(timespec="minutes") for value in hourly["time"]]
    if not times or len(times) > 144 or any(len(hourly[key]) != len(times) for key in METRICS):
        raise ValueError("Unexpected forecast data range")
    measurements = {
        key: [numeric_value(value) for value in hourly[key]]
        for key in METRICS
    }
    if not any(value is not None for series in measurements.values() for value in series):
        raise ValueError("Forecast contained no numeric observations")
    return {
        "current": {"time": current_time, **{key: numeric_value(current.get(key)) for key in METRICS}},
        "hourly": {"time": times, **measurements},
    }


def openaq_api_key():
    key = os.environ.get("OPENAQ_API_KEY") or dotenv_values(PROJECT_ROOT / ".env").get("OPENAQ_API_KEY")
    key = (key or "").strip()
    return "" if key.lower().startswith("your") else key


def fetch_station(city):
    key = openaq_api_key()
    if not key:
        return {"configured": False}
    latitude, longitude = CITIES[city]
    with httpx.Client(
        base_url="https://api.openaq.org/v3",
        headers={"X-API-Key": key},
        timeout=TIMEOUT,
    ) as client:
        locations_response = client.get("/locations", params={
            "coordinates": f"{latitude},{longitude}", "radius": 25000, "limit": 100, "iso": "IN",
        })
        locations_response.raise_for_status()
        locations = [
            location for location in locations_response.json()["results"]
            if not location.get("isMobile") and any(
                (sensor.get("parameter") or {}).get("name") in STATION_POLLUTANTS
                for sensor in (location.get("sensors") or [])
            )
        ]
        if not locations:
            return {"configured": True, "readings": []}
        station = max(locations, key=lambda location: (location.get("datetimeLast") or {}).get("utc") or "")
        latest_response = client.get(f"/locations/{int(station['id'])}/latest", params={"limit": 100})
        latest_response.raise_for_status()

    sensors = {sensor["id"]: sensor["parameter"] for sensor in station["sensors"]}
    readings = []
    for result in latest_response.json()["results"]:
        parameter = sensors.get(result["sensorsId"], {})
        label = STATION_POLLUTANTS.get(parameter.get("name"))
        value = numeric_value(result.get("value"))
        if label and value is not None:
            readings.append({
                "name": label, "value": value, "unit": parameter.get("units", ""),
                "timestamp": datetime.fromisoformat(result["datetime"]["utc"]).astimezone(timezone.utc),
            })
    return {
        "configured": True,
        "name": station["name"],
        "id": int(station["id"]),
        "provider": (station.get("provider") or {}).get("name"),
        "owner": (station.get("owner") or {}).get("name"),
        "readings": sorted(readings, key=lambda reading: reading["timestamp"], reverse=True),
    }


forecast_feed = CityFeed(fetch_forecast)
station_feed = CityFeed(fetch_station)
