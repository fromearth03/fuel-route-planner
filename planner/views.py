import logging
from math import isfinite
from time import perf_counter
from uuid import uuid4

from django.conf import settings
from django.core.cache import cache
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .corridor import NoStations, corridor_candidates, station_index
from .locations import parse_location
from .optimizer import MILES_PER_GALLON, UnreachableRoute, optimize_fuel
from .routing import NoDrivingRoute, RoutingUnavailable, route_for

logger = logging.getLogger(__name__)


@api_view(["GET", "POST"])
def route(request):
    started = perf_counter()
    supplied = request.query_params if request.method == "GET" else request.data
    if not hasattr(supplied, "get"):
        return Response({"detail": "Send an object with start and finish fields."}, status=400)
    points = []
    errors = {}
    for field in ("start", "finish"):
        try:
            points.append(parse_location(supplied.get(field)))
        except ValueError as error:
            errors[field] = str(error)
    try:
        stop_penalty = float(request.query_params.get("stop_penalty", settings.FUEL_STOP_PENALTY_USD))
        if not isfinite(stop_penalty) or stop_penalty < 0:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        errors["stop_penalty"] = "Enter a finite, non-negative number."
    if errors:
        return Response(errors, status=400)

    try:
        index = station_index()
        (total_miles, geometry), router_calls, router_ms = route_for(*points)
        candidates = corridor_candidates(geometry["coordinates"], total_miles, index)
        plan = optimize_fuel(total_miles, candidates, stop_penalty)
    except (NoDrivingRoute, UnreachableRoute) as error:
        return Response({"detail": str(error)}, status=422)
    except RoutingUnavailable as error:
        logger.warning("Routing failed: %s", error)
        return Response({"detail": str(error)}, status=502)
    except NoStations as error:
        return Response({"detail": str(error)}, status=503)

    stops = []
    features = []
    for purchase in plan:
        candidate = purchase.candidate
        station = index.stations[candidate.stop_id]
        stop = {
            "stop_id": station.stop_id,
            "name": station.name,
            "address": station.address,
            "city": station.city,
            "state": station.state,
            "price_per_gallon": float(station.price),
            "latitude": station.latitude,
            "longitude": station.longitude,
            "route_mile": round(candidate.mile, 3),
            "gallons": round(purchase.gallons, 4),
            "cost": round(purchase.cost, 2),
        }
        stops.append(stop)
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [station.longitude, station.latitude]},
            "properties": stop,
        })

    total_cost = round(sum(purchase.cost for purchase in plan), 2)
    total_gallons = round(total_miles / MILES_PER_GALLON, 4)
    map_id = uuid4()
    mapped_stops = {"type": "FeatureCollection", "features": features}
    cache.set(f"map:{map_id}", {
        "route": geometry,
        "stops_geojson": mapped_stops,
        "total_cost": total_cost,
        "total_miles": round(total_miles, 3),
        "total_gallons": total_gallons,
    }, settings.MAP_CACHE_TTL)

    local_ms = max(0.0, (perf_counter() - started) * 1000 - router_ms)
    return Response({
        "total_miles": round(total_miles, 3),
        "total_gallons": total_gallons,
        "total_cost": total_cost,
        "stop_count": len(stops),
        "stop_penalty": stop_penalty,
        "fuel_stops": stops,
        "route": geometry,
        "stops_geojson": mapped_stops,
        "map_url": request.build_absolute_uri(reverse("route-map", args=[map_id])),
        "routing_api_calls": router_calls,
        "timing_ms": {"routing": round(router_ms, 1), "local": round(local_ms, 1)},
    })


def route_map(request, map_id):
    result = cache.get(f"map:{map_id}")
    if result is None:
        raise Http404("This route map has expired or does not exist.")
    return render(request, "planner/map.html", {"result": result})
