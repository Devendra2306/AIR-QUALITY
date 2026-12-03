"""Regression checks for forecast cache behavior and station metadata."""

import unittest
from unittest.mock import patch

import httpx

from app.dashboard.live_data import (
    METRICS,
    REFRESH_SECONDS,
    STALE_SECONDS,
    CityFeed,
    fetch_forecast,
    fetch_station,
)
from app.dashboard.live_views import forecast_chart, forecast_csv


class LiveDataTests(unittest.TestCase):
    def test_cache_reuses_results_and_expires_stale_data(self):
        now = 100.0
        requests = []

        def fetch(city):
            requests.append(city)
            if len(requests) > 1:
                raise httpx.ReadTimeout("provider timeout")
            return {"temperature": 20}

        cache = CityFeed(fetch)
        with patch("app.dashboard.live_data.monotonic", side_effect=lambda: now):
            initial = cache.get("New Delhi")
            self.assertFalse(initial.stale)
            self.assertIs(cache.get("New Delhi"), initial)
            now += REFRESH_SECONDS
            with self.assertLogs("app.dashboard.live_data", level="WARNING"):
                fallback = cache.get("New Delhi")
            self.assertTrue(fallback.stale)
            self.assertEqual(fallback.fetched_at, initial.fetched_at)
            self.assertIs(cache.get("New Delhi"), fallback)
            now += STALE_SECONDS
            with self.assertLogs("app.dashboard.live_data", level="WARNING"):
                expired = cache.get("New Delhi")
            self.assertIsNone(expired.data)
        self.assertEqual(len(requests), 3)

    def test_forecast_preserves_missing_values_and_exports_periods(self):
        times = ["2026-12-03T09:00", "2026-12-03T10:00"]
        readings = {name: [None, 10] for name in METRICS}
        payload = {
            "current": {"time": times[0], "us_aqi": 50, "pm2_5": -1},
            "hourly": {"time": times, **readings, "us_aqi": [50, 60]},
        }
        response = httpx.Response(200, json=payload, request=httpx.Request("GET", "https://example.org"))
        with patch("app.dashboard.live_data.httpx.get", return_value=response):
            forecast = fetch_forecast("New Delhi")
        self.assertIsNone(forecast["current"]["pm2_5"])
        self.assertIsNone(forecast["hourly"]["pm10"][0])
        csv = forecast_csv({"New Delhi": forecast})
        self.assertIn("New Delhi,2026-12-03T09:00,historical estimate,Open-Meteo / CAMS,50,", csv)
        self.assertIn("New Delhi,2026-12-03T10:00,forecast,Open-Meteo / CAMS,60,", csv)
        chart = forecast_chart({"New Delhi": forecast}, "us_aqi")
        self.assertEqual(chart.data[-1].line.dash, "dash")

    def test_station_uses_observation_metadata_and_timestamp(self):
        def send(request):
            self.assertEqual(request.headers["X-API-Key"], "mock-key")
            if request.url.path.endswith("/latest"):
                return httpx.Response(200, json={"results": [{
                    "sensorsId": 17, "value": 0, "datetime": {"utc": "2026-12-03T12:00:00Z"},
                }]})
            self.assertEqual(request.url.params["radius"], "25000")
            return httpx.Response(200, json={"results": [{
                "id": 27, "name": "Station A", "isMobile": False, "provider": {"name": "Source A"},
                "datetimeLast": {"utc": "2026-12-03T12:00:00Z"},
                "sensors": [{"id": 17, "parameter": {"name": "pm25", "units": "µg/m³"}}],
            }]})

        client = httpx.Client(
            base_url="https://api.openaq.org/v3",
            headers={"X-API-Key": "mock-key"},
            transport=httpx.MockTransport(send),
        )
        with (
            patch("app.dashboard.live_data.openaq_api_key", return_value="mock-key"),
            patch("app.dashboard.live_data.httpx.Client", return_value=client),
        ):
            station = fetch_station("New Delhi")
        self.assertEqual(station["provider"], "Source A")
        self.assertEqual(station["readings"][0]["value"], 0)
        self.assertEqual(station["readings"][0]["timestamp"].isoformat(), "2026-12-03T12:00:00+00:00")


if __name__ == "__main__":
    unittest.main()
