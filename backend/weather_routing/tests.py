from datetime import UTC, datetime
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from weather_routing.services.osrm import RawRoute, fetch_three_routes
from weather_routing.services.risk import (
    RISK_HIGH,
    RISK_LOW,
    RISK_MODERATE,
    RISK_NO_TRAVEL,
    RISK_SEVERE,
    build_recommendation_reason,
    classify_rain_risk,
    classify_snow_risk,
    classify_weather_risk,
    classify_wind_risk,
    route_sort_key,
)
from weather_routing.services.weather import HourlyWeatherSeries, _parse_open_meteo_response


class RiskAndLoadRulesTests(TestCase):
    def test_wind_thresholds_and_load_rules(self) -> None:
        # Base wind brackets at light load
        self.assertEqual(classify_wind_risk(24.9, 20000)[0], RISK_LOW)
        self.assertEqual(classify_wind_risk(25.0, 20000)[0], RISK_MODERATE)
        self.assertEqual(classify_wind_risk(34.9, 20000)[0], RISK_MODERATE)
        self.assertEqual(classify_wind_risk(35.0, 40000)[0], RISK_HIGH)
        self.assertEqual(classify_wind_risk(44.9, 40000)[0], RISK_HIGH)
        self.assertEqual(classify_wind_risk(45.0, 30000)[0], RISK_SEVERE)
        self.assertEqual(classify_wind_risk(54.9, 30000)[0], RISK_SEVERE)

        # Load rules
        self.assertEqual(classify_wind_risk(55.0, 0)[0], RISK_NO_TRAVEL)
        self.assertEqual(classify_wind_risk(45.0, 30001)[0], RISK_NO_TRAVEL)
        self.assertTrue(classify_wind_risk(45.0, 30001)[1])
        self.assertEqual(classify_wind_risk(35.0, 40001)[0], RISK_SEVERE)
        self.assertTrue(classify_wind_risk(35.0, 40001)[1])

    def test_rain_thresholds(self) -> None:
        self.assertEqual(classify_rain_risk(0.09)[0], RISK_LOW)
        self.assertEqual(classify_rain_risk(0.10)[0], RISK_MODERATE)
        self.assertEqual(classify_rain_risk(0.24)[0], RISK_MODERATE)
        self.assertEqual(classify_rain_risk(0.25)[0], RISK_HIGH)
        self.assertEqual(classify_rain_risk(0.49)[0], RISK_HIGH)
        self.assertEqual(classify_rain_risk(0.50)[0], RISK_SEVERE)
        self.assertEqual(classify_rain_risk(1.00)[0], RISK_SEVERE)
        self.assertEqual(classify_rain_risk(1.01)[0], RISK_NO_TRAVEL)

    def test_snow_thresholds(self) -> None:
        self.assertEqual(classify_snow_risk(0.49)[0], RISK_LOW)
        self.assertEqual(classify_snow_risk(0.50)[0], RISK_MODERATE)
        self.assertEqual(classify_snow_risk(0.99)[0], RISK_MODERATE)
        self.assertEqual(classify_snow_risk(1.00)[0], RISK_HIGH)
        self.assertEqual(classify_snow_risk(1.99)[0], RISK_HIGH)
        self.assertEqual(classify_snow_risk(2.00)[0], RISK_SEVERE)
        self.assertEqual(classify_snow_risk(3.00)[0], RISK_SEVERE)
        self.assertEqual(classify_snow_risk(3.01)[0], RISK_NO_TRAVEL)

    def test_combined_risk_picks_worst_condition(self) -> None:
        risk = classify_weather_risk(
            wind_mph=10.0, rain_in_hr=0.60, snow_in_hr=0.2, load_weight_lbs=10000
        )
        self.assertEqual(risk.score, RISK_SEVERE)
        self.assertEqual(risk.label, "Severe")

    def test_route_recommendation_priority_order(self) -> None:
        def make_route(name, no_tr, sev, high, avg, hrs):
            return {
                "name": name,
                "duration_hours": hrs,
                "risk_summary": {
                    "average_risk_score": avg,
                    "miles_by_risk": {
                        "Low": 100.0,
                        "Moderate": 0.0,
                        "High": high,
                        "Severe": sev,
                        "No Travel": no_tr,
                    },
                },
            }

        routes = [
            make_route("fastest-severe", 0.0, 25.0, 0.0, 0.5, 4.0),
            make_route("no-travel", 10.0, 0.0, 0.0, 0.2, 3.0),
            make_route("clean-slower", 0.0, 0.0, 0.0, 0.2, 6.0),
            make_route("clean-faster", 0.0, 0.0, 0.0, 0.2, 5.0),
            make_route("some-high", 0.0, 0.0, 25.0, 0.1, 4.0),
        ]
        routes.sort(key=route_sort_key)
        self.assertEqual(
            [r["name"] for r in routes],
            ["clean-faster", "clean-slower", "some-high", "fastest-severe", "no-travel"],
        )

    def test_recommendation_reason_matches_sort_tiebreaker(self) -> None:
        route_a = {
            "name": "Via Baggs, WY",
            "duration_hours": 10.58,
            "risk_summary": {
                "average_risk_score": 0.089,
                "miles_by_risk": {
                    "Low": 500.0,
                    "Moderate": 62.3,
                    "High": 0.0,
                    "Severe": 0.0,
                    "No Travel": 0.0,
                },
            },
        }
        route_b = {
            "name": "Via Battlement Mesa, CO",
            "duration_hours": 9.90,
            "risk_summary": {
                "average_risk_score": 0.094,
                "miles_by_risk": {
                    "Low": 480.0,
                    "Moderate": 53.1,
                    "High": 0.0,
                    "Severe": 0.0,
                    "No Travel": 0.0,
                },
            },
        }
        ranked = sorted([route_a, route_b], key=route_sort_key)
        self.assertEqual(ranked[0]["name"], "Via Battlement Mesa, CO")
        reason = build_recommendation_reason(ranked[0], ranked[1:])
        self.assertIn("9.9h vs 10.6h", reason)


class WeatherAndOSRMTests(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def test_open_meteo_handles_single_dict_and_multi_list(self) -> None:
        single = {
            "hourly": {
                "time": ["2026-12-24T00:00", "2026-12-24T01:00"],
                "wind_speed_10m": [12.0, None],
                "rain": [0.1, 0.25],
                "showers": [0.05, 0.15],
                "snowfall": [0.0, 0.0],
                "temperature_2m": [0.0, 10.0],
            }
        }
        parsed_single = _parse_open_meteo_response(single)
        self.assertEqual(len(parsed_single), 1)
        self.assertEqual(parsed_single[0].wind_mph, [12.0, 0.0])
        self.assertAlmostEqual(parsed_single[0].rain_in_hr[0], 0.15, places=4)
        self.assertAlmostEqual(parsed_single[0].rain_in_hr[1], 0.40, places=4)
        self.assertAlmostEqual(parsed_single[0].temp_f[0], 32.0)

        parsed_multi = _parse_open_meteo_response([single, single])
        self.assertEqual(len(parsed_multi), 2)

    @patch("weather_routing.services.osrm._fetch_via_candidate")
    @patch("weather_routing.services.osrm._fetch_osrm_request")
    def test_osrm_fallback_generates_three_routes(self, mock_req, mock_via) -> None:
        # Primary call returns only 1 route
        mock_req.return_value = {
            "code": "Ok",
            "routes": [
                {
                    "distance": 160934.4,
                    "duration": 7200.0,
                    "geometry": "_p~iF~ps|U_ulLnnqC_mqNvxq`@",
                }
            ],
        }
        mock_via.side_effect = [
            RawRoute(120.0, 2.2, [(39.7, -104.9), (40.5, -106.0), (40.7, -111.8)], "Via A"),
            RawRoute(140.0, 2.5, [(39.7, -104.9), (39.0, -107.0), (40.7, -111.8)], "Via B"),
            RawRoute(160.0, 2.8, [(39.7, -104.9), (41.0, -108.0), (40.7, -111.8)], "Via C"),
            RawRoute(180.0, 3.0, [(39.7, -104.9), (38.5, -108.0), (40.7, -111.8)], "Via D"),
            RawRoute(200.0, 3.2, [(39.7, -104.9), (41.5, -108.5), (40.7, -111.8)], "Via E"),
            RawRoute(220.0, 3.4, [(39.7, -104.9), (38.0, -108.5), (40.7, -111.8)], "Via F"),
        ]
        routes = fetch_three_routes(39.7392, -104.9903, 40.7608, -111.8910)
        self.assertEqual(len(routes), 3)


class RouteAnalyzeAPITests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.client = APIClient()

    def test_geocode_autocomplete_returns_us_places(self) -> None:
        resp = self.client.get("/api/geocode/", {"q": "Den"})
        self.assertEqual(resp.status_code, 200)
        labels = [item["label"] for item in resp.json()["results"]]
        self.assertIn("Denver, CO", labels)

    def test_invalid_sample_interval_returns_400(self) -> None:
        resp = self.client.post(
            "/api/routes/analyze/",
            {
                "origin": "Denver, CO",
                "destination": "Salt Lake City, UT",
                "load_weight_lbs": 35000,
                "sample_interval_miles": 15,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 400)

    @patch("weather_routing.services.planner.fetch_weather_grid")
    @patch("weather_routing.services.planner.fetch_three_routes")
    def test_analyze_returns_three_routes_and_49_hour_heatmap(
        self, mock_routes, mock_weather
    ) -> None:
        mock_routes.return_value = [
            RawRoute(100.0, 2.0, [(39.74, -104.99), (40.2, -108.0), (40.76, -111.89)], "I-80"),
            RawRoute(110.0, 2.2, [(39.74, -104.99), (39.1, -108.0), (40.76, -111.89)], "I-70"),
            RawRoute(120.0, 2.4, [(39.74, -104.99), (41.2, -108.0), (40.76, -111.89)], "North"),
        ]
        times = [f"2026-12-24T{h % 24:02d}:00" for h in range(49)]
        series = HourlyWeatherSeries(
            time_to_index={t: i for i, t in enumerate(times)},
            times=times,
            wind_mph=[15.0] * 49,
            rain_in_hr=[0.0] * 49,
            snow_in_hr=[0.0] * 49,
            temp_f=[45.0] * 49,
        )

        def fake_grid(coords):
            return {(round(lat * 4) / 4, round(lon * 4) / 4): series for lat, lon in coords}

        mock_weather.side_effect = fake_grid

        resp = self.client.post(
            "/api/routes/analyze/",
            {
                "origin": "Denver, CO",
                "destination": "Salt Lake City, UT",
                "departure_time": datetime(2026, 12, 24, 12, 0, tzinfo=UTC).isoformat(),
                "load_weight_lbs": 42000,
                "sample_interval_miles": 25,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(len(data["routes"]), 3)
        self.assertEqual(sum(1 for r in data["routes"] if r["is_recommended"]), 1)
        self.assertIn("travel_not_advised", data)
        self.assertFalse(data["travel_not_advised"])
        self.assertIn("Recommended", data["routes"][0]["tags"])
        self.assertEqual(data["heatmap"]["hours_count"], 49)
        self.assertGreater(len(data["heatmap"]["points"]), 0)
