"""Rebuild the bundled offline geography from local Census and GeoNames archives."""
import argparse
import csv
import gzip
import io
import json
import re
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from planner.locations import STATES, city_key

DATA_DIR = Path(__file__).resolve().parent
CENSUS_SUFFIX = re.compile(r" (?:city|town|village|borough|municipality|CDP|corporation)(?: \(balance\))?$")
KML = {"kml": "http://www.opengis.net/kml/2.2"}


def read_geonames(archive_path):
    places = {}
    with ZipFile(archive_path) as archive, archive.open("US.txt") as data:
        for raw_line in data:
            fields = raw_line.decode("utf-8").rstrip("\n").split("\t")
            name, lat, lon, feature_class, code, state = (
                fields[1], fields[4], fields[5], fields[6], fields[7], fields[10]
            )
            if state not in STATES or feature_class != "P" or code in {"PPLH", "PPLQ", "PPLW"}:
                continue
            key = city_key(name), state
            population = int(fields[14] or 0)
            if key not in places or population > places[key][0]:
                places[key] = population, lat, lon
    return places


def build_places(census_path, geonames_path):
    places = {key: values[1:] for key, values in read_geonames(geonames_path).items()}
    census_places = {}
    with ZipFile(census_path) as archive, archive.open("2025_Gaz_place_national.txt") as data:
        for row in csv.DictReader(io.TextIOWrapper(data, encoding="utf-8"), delimiter="|"):
            state = row["USPS"]
            if state not in STATES:
                continue
            key = city_key(CENSUS_SUFFIX.sub("", row["NAME"])), state
            area = int(row["ALAND"])
            if key not in census_places or area > census_places[key][0]:
                census_places[key] = area, row["INTPTLAT"], row["INTPTLONG"]
    places.update({key: values[1:] for key, values in census_places.items()})
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    for (name, state), coordinates in sorted(places.items()):
        writer.writerow((name, state, *coordinates))
    (DATA_DIR / "places.csv.gz").write_bytes(gzip.compress(output.getvalue().encode(), mtime=0))


def build_boundaries(archive_path):
    with ZipFile(archive_path) as archive:
        document = ElementTree.fromstring(archive.read("cb_2025_us_state_500k.kml"))
    polygons = []
    for placemark in document.findall(".//kml:Placemark", KML):
        state = placemark.findtext(".//kml:SimpleData[@name='STUSPS']", namespaces=KML)
        if state not in STATES:
            continue
        for polygon in placemark.findall(".//kml:Polygon", KML):
            rings = []
            for boundary in polygon.findall("kml:outerBoundaryIs", KML) + polygon.findall("kml:innerBoundaryIs", KML):
                raw = boundary.findtext(".//kml:coordinates", namespaces=KML)
                rings.append([tuple(map(float, point.split(",")[:2])) for point in raw.split()])
            polygons.append(rings)
    if not polygons:
        raise ValueError("No U.S. state polygons found in the Census archive.")
    encoded = json.dumps(polygons, separators=(",", ":")).encode()
    (DATA_DIR / "us-boundaries.json.gz").write_bytes(gzip.compress(encoded, mtime=0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("census_places")
    parser.add_argument("geonames")
    parser.add_argument("census_states")
    args = parser.parse_args()
    build_places(args.census_places, args.geonames)
    build_boundaries(args.census_states)
