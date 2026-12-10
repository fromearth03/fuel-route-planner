import csv
import gzip
import json
import math
import re
import unicodedata
from functools import cache

import numpy as np
from django.conf import settings

STATES = frozenset("""
    AK AL AR AZ CA CO CT DC DE FL GA HI IA ID IL IN KS KY LA MA MD ME MI
    MN MO MS MT NC ND NE NH NJ NM NV NY OH OK OR PA RI SC SD TN TX UT VA
    VT WA WI WV WY
""".split())
COORDINATE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?", re.IGNORECASE)


def city_key(name):
    text = unicodedata.normalize("NFKD", name.casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.replace("'", "").replace("’", "")
    words = re.findall(r"[^\W_]+", text)
    abbreviations = {"st": "saint", "ste": "sainte", "ft": "fort", "mt": "mount"}
    return "".join(abbreviations.get(word, word) for word in words)


@cache
def gazetteer():
    with gzip.open(settings.DATA_DIR / "places.csv.gz", "rt", encoding="utf-8", newline="") as places:
        return {
            (name, state): (float(latitude), float(longitude))
            for name, state, latitude, longitude in csv.reader(places)
        }


@cache
def us_boundaries():
    with gzip.open(settings.DATA_DIR / "us-boundaries.json.gz", "rt", encoding="utf-8") as source:
        polygons = json.load(source)
    boundaries = []
    for polygon in polygons:
        rings = [np.asarray(ring, dtype=float) for ring in polygon]
        low = rings[0].min(axis=0)
        high = rings[0].max(axis=0)
        boundaries.append((float(low[0]), float(low[1]), float(high[0]), float(high[1]), rings))
    return boundaries


def inside_ring(latitude, longitude, ring):
    """Count crossings of a ray cast east from the point."""
    start_x, start_y = ring[:-1].T
    end_x, end_y = ring[1:].T
    crossing = (start_y > latitude) != (end_y > latitude)
    x = start_x[crossing]
    y = start_y[crossing]
    intersection = x + (latitude - y) * (end_x[crossing] - x) / (end_y[crossing] - y)
    return np.count_nonzero(longitude < intersection) % 2 == 1


def in_usa(latitude, longitude):
    for west, south, east, north, rings in us_boundaries():
        if west <= longitude <= east and south <= latitude <= north:
            if inside_ring(latitude, longitude, rings[0]) and not any(
                inside_ring(latitude, longitude, hole) for hole in rings[1:]
            ):
                return True
    return False


def parse_location(value):
    if not isinstance(value, str) or len(value) > 150:
        raise ValueError("Use 'City, ST' or 'latitude,longitude'.")
    parts = [part.strip() for part in value.split(",")]
    if len(parts) != 2 or not all(parts):
        raise ValueError("Use 'City, ST' or 'latitude,longitude'.")
    first, second = parts
    if COORDINATE.fullmatch(first) and COORDINATE.fullmatch(second):
        latitude, longitude = float(first), float(second)
        if math.isfinite(latitude) and math.isfinite(longitude) and in_usa(latitude, longitude):
            return latitude, longitude
        raise ValueError("Coordinates must be within the United States.")

    state = second.upper()
    if state not in STATES:
        raise ValueError("Use a U.S. state or District of Columbia abbreviation.")
    try:
        return gazetteer()[city_key(first), state]
    except KeyError:
        raise ValueError(f"Unknown U.S. city: {first}, {state}.") from None
