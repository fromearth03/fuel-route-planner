import csv
import gzip
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from planner.locations import city_key, gazetteer
from planner.models import Station


def geocode_stations(source):
    by_id = {}
    raw_rows = 0
    for row in csv.DictReader(source):
        raw_rows += 1
        stop_id = int(row["OPIS Truckstop ID"])
        price = Decimal(row["Retail Price"])
        if stop_id <= 0 or not price.is_finite() or price <= 0:
            raise ValueError(f"Invalid station ID or fuel price on CSV row {raw_rows + 1}.")
        if stop_id not in by_id or price < by_id[stop_id][0]:
            by_id[stop_id] = price, row

    places = gazetteer()
    stations = []
    unmatched = set()
    for stop_id, (price, row) in sorted(by_id.items()):
        city = row["City"].strip()
        state = row["State"].strip().upper()
        point = places.get((city_key(city), state))
        if point is None:
            unmatched.add(f"{city}, {state}")
            continue
        stations.append({
            "stop_id": stop_id,
            "name": row["Truckstop Name"].strip(),
            "address": row["Address"].strip(),
            "city": city,
            "state": state,
            "price": str(price),
            "latitude": point[0],
            "longitude": point[1],
        })
    return {
        "raw_rows": raw_rows,
        "unique_stations": len(by_id),
        "unmatched_places": sorted(unmatched),
        "stations": stations,
    }


class Command(BaseCommand):
    help = "Load the bundled stations or geocode a source price CSV using the offline gazetteer."

    def add_arguments(self, parser):
        parser.add_argument("--csv", type=Path, help="Source fuel price CSV to geocode.")
        parser.add_argument("--write-fixture", type=Path, help="Save the processed data when using --csv.")

    def handle(self, *args, **options):
        source = options["csv"]
        fixture = options["write_fixture"]
        if fixture and not source:
            raise CommandError("--write-fixture requires --csv.")
        try:
            if source:
                with source.open(encoding="utf-8-sig", newline="") as csv_file:
                    result = geocode_stations(csv_file)
            else:
                with gzip.open(settings.DATA_DIR / "stations.json.gz", "rt", encoding="utf-8") as data:
                    result = json.load(data)
        except (OSError, KeyError, ValueError, InvalidOperation) as error:
            raise CommandError(f"Could not read station data: {error}") from error

        stations = result["stations"]
        unique = result["unique_stations"]
        if not stations or not unique:
            raise CommandError("No geocoded stations found. Existing data was kept.")
        with transaction.atomic():
            Station.objects.all().delete()
            Station.objects.bulk_create(Station(**station) for station in stations)
        if fixture:
            encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()
            fixture.write_bytes(gzip.compress(encoded, mtime=0))

        self.stdout.write(self.style.SUCCESS(
            f"Loaded {len(stations):,}/{unique:,} unique stations ({len(stations) / unique:.2%}). "
            f"Skipped {unique - len(stations):,} unmatched stations and "
            f"removed {result['raw_rows'] - unique:,} duplicate rows."
        ))
        if options["verbosity"] >= 2 and result["unmatched_places"]:
            self.stdout.write("Unmatched places: " + "; ".join(result["unmatched_places"]))
