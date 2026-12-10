import io
import json
from urllib.error import URLError
from urllib.parse import urlsplit
from unittest.mock import patch

from django.core.cache import cache
from rest_framework.test import APITestCase

from planner.corridor import station_index
from planner.models import Station


class RouteAPITests(APITestCase):
    def setUp(self):
        cache.clear()
        station_index.cache_clear()
        self.addCleanup(cache.clear)
        self.addCleanup(station_index.cache_clear)
        Station.objects.create(
            stop_id=12, name="Test Truck Stop", address="123 Main St", city="Dallas", state="TX",
            price="3.25", latitude=32.7767, longitude=-96.7970,
        )
        self.locations = {"start": "32.7767,-96.7970", "finish": "30.2672,-97.7431"}

    @patch("planner.routing.urlopen")
    def test_route_and_map_share_geometry_and_make_one_router_call(self, urlopen):
        geometry = {"type": "LineString", "coordinates": [[-96.797, 32.7767], [-97.7431, 30.2672]]}
        upstream = {"code": "Ok", "routes": [{"distance": 1609.344 * 200, "geometry": geometry}]}
        urlopen.return_value = io.BytesIO(json.dumps(upstream).encode())

        response = self.client.post("/api/route/", self.locations, format="json")
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["route"], geometry)
        self.assertEqual(result["routing_api_calls"], 1)
        self.assertEqual(result["total_miles"], 200)
        self.assertEqual(result["total_gallons"], 20)
        self.assertEqual(result["total_cost"], 65)
        point = result["stops_geojson"]["features"][0]
        self.assertEqual(point["geometry"], {"type": "Point", "coordinates": [-96.797, 32.7767]})
        self.assertEqual(point["properties"], result["fuel_stops"][0])

        map_response = self.client.get(urlsplit(result["map_url"]).path)
        self.assertEqual(map_response.status_code, 200)
        self.assertContains(map_response, "Test Truck Stop")
        self.assertEqual(map_response.context["result"]["route"], geometry)
        self.assertEqual(map_response.context["result"]["stops_geojson"], result["stops_geojson"])
        cached = self.client.get("/api/route/", self.locations)
        self.assertEqual(cached.status_code, 200)
        self.assertEqual(cached.json()["routing_api_calls"], 0)
        urlopen.assert_called_once()
        url = urlopen.call_args.args[0].full_url
        self.assertIn("/driving/-96.79700,32.77670;-97.74310,30.26720?", url)
        self.assertIn("overview=full&geometries=geojson", url)

    @patch("planner.routing.urlopen")
    def test_router_error_returns_502(self, urlopen):
        urlopen.side_effect = URLError("Connection failed")
        response = self.client.get("/api/route/", self.locations)
        self.assertEqual(response.status_code, 502)
        self.assertIn("unavailable", response.json()["detail"])
        urlopen.assert_called_once()

    @patch("planner.routing.urlopen")
    def test_invalid_start_returns_400_without_routing(self, urlopen):
        response = self.client.get("/api/route/", {**self.locations, "start": "Toronto, ON"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("start", response.json())
        urlopen.assert_not_called()
