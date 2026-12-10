from dataclasses import dataclass
from functools import cache

import numpy as np
from django.db import OperationalError

from .models import Station
from .optimizer import Candidate

EARTH_RADIUS_MILES = 3958.7613
CORRIDOR_MILES = 10
SEGMENTS_PER_BATCH = 256


class NoStations(RuntimeError):
    pass


@dataclass
class StationIndex:
    stations: dict
    latitudes: np.ndarray
    longitudes: np.ndarray


@cache
def station_index():
    try:
        stations = list(Station.objects.order_by("stop_id"))
    except OperationalError as error:
        if "no such table" not in str(error):
            raise
        raise NoStations("Station data is unavailable. Run migrate and load_stations.") from error
    if not stations:
        raise NoStations("Station data is unavailable. Run load_stations.")
    return StationIndex(
        {station.stop_id: station for station in stations},
        np.radians([station.latitude for station in stations]),
        np.radians([station.longitude for station in stations]),
    )


def haversine(lat1, lon1, lat2, lon2):
    a = np.sin((lat2 - lat1) / 2) ** 2
    a += np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def corridor_candidates(coordinates, total_miles, index):
    longitudes, latitudes = np.radians(coordinates).T
    longitudes = np.unwrap(longitudes)
    start_distances = haversine(latitudes[0], longitudes[0], index.latitudes, index.longitudes)
    segment_miles = haversine(latitudes[:-1], longitudes[:-1], latitudes[1:], longitudes[1:])
    prefix_miles = np.concatenate(([0], np.cumsum(segment_miles)))
    if not prefix_miles[-1]:
        prefix_miles[-1] = 1
    scale = total_miles / prefix_miles[-1]
    best_distance = np.full(index.latitudes.size, np.inf)
    best_mile = np.zeros(index.latitudes.size)
    radius = CORRIDOR_MILES / EARTH_RADIUS_MILES

    for offset in range(0, len(segment_miles), SEGMENTS_PER_BATCH):
        end = min(offset + SEGMENTS_PER_BATCH, len(segment_miles))
        lat = latitudes[offset:end + 1]
        lon = longitudes[offset:end + 1]
        # Unwrap station longitudes near this batch, including routes across 180 degrees.
        center = (lon.min() + lon.max()) / 2
        station_lon = center + (index.longitudes - center + np.pi) % (2 * np.pi) - np.pi
        south, north = lat.min() - radius, lat.max() + radius
        longitude_pad = radius / max(np.cos(max(abs(south), abs(north))), 0.01)
        nearby = np.flatnonzero(
            (index.latitudes >= south) & (index.latitudes <= north)
            & (station_lon >= lon.min() - longitude_pad)
            & (station_lon <= lon.max() + longitude_pad)
        )
        if not nearby.size:
            continue

        # Project onto each short segment in a local plane, then measure the offset by haversine.
        station_lat = index.latitudes[nearby, None]
        station_lon = station_lon[nearby, None]
        longitude_scale = np.cos(station_lat)
        dx = np.diff(lon) * longitude_scale
        dy = np.diff(lat)
        x = (station_lon - lon[:-1]) * longitude_scale
        y = station_lat - lat[:-1]
        denominator = dx**2 + dy**2
        fraction = np.divide(
            x * dx + y * dy, denominator, out=np.zeros_like(x), where=denominator > 0
        ).clip(0, 1)
        distances = haversine(
            station_lat, station_lon,
            lat[:-1] + fraction * dy, lon[:-1] + fraction * np.diff(lon),
        )
        row = np.arange(nearby.size)
        segment = distances.argmin(axis=1)
        distance = distances[row, segment]
        improved = distance < best_distance[nearby]
        best_distance[nearby[improved]] = distance[improved]
        segment_index = offset + segment[improved]
        best_mile[nearby[improved]] = scale * (
            prefix_miles[segment_index] + fraction[row[improved], segment[improved]] * segment_miles[segment_index]
        )

    # Allow a full-trip budget with an empty departure tank by modelling nearby fuel at mile zero.
    near_start = start_distances <= CORRIDOR_MILES
    best_mile[near_start] = 0
    return [
        Candidate(stop_id, float(best_mile[row]), float(index.stations[stop_id].price))
        for row, stop_id in enumerate(index.stations)
        if near_start[row] or best_distance[row] <= CORRIDOR_MILES
    ]
