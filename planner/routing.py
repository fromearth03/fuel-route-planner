import hashlib
import json
import logging
import math
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache

METERS_PER_MILE = 1609.344
logger = logging.getLogger(__name__)


class RoutingUnavailable(RuntimeError):
    pass


class NoDrivingRoute(ValueError):
    pass


def route_for(start, finish):
    points = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in (start, finish))
    url = f"{settings.OSRM_BASE_URL}/route/v1/driving/{points}?overview=full&geometries=geojson"
    cache_key = "osrm:" + hashlib.sha256(url.encode()).hexdigest()
    cached = cache.get(cache_key)
    if cached is not None:
        return cached, 0, 0.0

    request = Request(url, headers={"User-Agent": "SpotterFuelRoutePlanner/1.0"})
    started = perf_counter()
    try:
        try:
            with urlopen(request, timeout=settings.OSRM_TIMEOUT) as response:
                payload = json.load(response)
        except HTTPError as error:
            if error.code != 400:
                error.close()
                raise
            with error:
                payload = json.load(error)
        if payload["code"] in {"NoRoute", "NoSegment"}:
            raise NoDrivingRoute("The routing service could not find a drivable route.")
        if payload["code"] != "Ok":
            raise RoutingUnavailable("The routing service could not complete the request.")
        route = payload["routes"][0]
        geometry = route["geometry"]
        distance = float(route["distance"])
        if geometry["type"] != "LineString" or len(geometry["coordinates"]) < 2:
            raise ValueError("Missing route geometry")
        if not all(
            math.isfinite(lon) and abs(lon) <= 180 and math.isfinite(lat) and abs(lat) <= 90
            for lon, lat in geometry["coordinates"]
        ):
            raise ValueError("Invalid route coordinates")
        if not math.isfinite(distance) or distance < 0:
            raise ValueError("Invalid route distance")
    except NoDrivingRoute:
        raise
    except (URLError, OSError, ValueError, TypeError, KeyError, IndexError, OverflowError) as error:
        raise RoutingUnavailable("The routing service is unavailable or returned an invalid route.") from error
    finally:
        router_ms = (perf_counter() - started) * 1000
        logger.debug("OSRM request completed in %.1f ms", router_ms)

    result = distance / METERS_PER_MILE, geometry
    cache.set(cache_key, result, settings.ROUTE_CACHE_TTL)
    return result, 1, router_ms
