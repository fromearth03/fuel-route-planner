# Spotter Fuel Route Planner

A Django REST API that finds a driving route between two U.S. locations and plans fuel purchases by balancing price against the number of stops. It returns the route and stop markers as GeoJSON, plus a Leaflet map link.

## Run locally

Use Python 3.12 or later. This project was tested with Python 3.14 and Django 6.1.4.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --no-cache-dir -r requirements.txt
python manage.py migrate
python manage.py load_stations
python manage.py runserver 127.0.0.1:8765
```

`load_stations` uses the bundled fixture, so setup after package installation needs no data downloads. Import [postman_collection.json](postman_collection.json) for three demo trips. The collection uses port 8765 and has a configurable `baseUrl`.

```bash
python manage.py test
```

## API

Send a GET with query parameters or a POST with a JSON object to `/api/route/`. Both accept `start` and `finish` as either `City, ST` or `latitude,longitude`.

For either method, use the `stop_penalty` query parameter to set a finite, non-negative penalty in USD per fuel stop. The `FUEL_STOP_PENALTY_USD` setting and environment variable default to `25`. Set `stop_penalty=0` to minimize fuel cost alone.

```bash
curl --get http://127.0.0.1:8765/api/route/ \
  --data-urlencode 'start=New York, NY' \
  --data-urlencode 'finish=Los Angeles, CA'
```

Response excerpt from the live run, with the coordinate array and stop list shortened.

```json
{
  "total_miles": 2810.492,
  "total_gallons": 281.0492,
  "total_cost": 865.76,
  "stop_count": 7,
  "stop_penalty": 25.0,
  "fuel_stops": [
    {
      "stop_id": 72087,
      "name": "DELTA",
      "address": "US-9",
      "city": "Jersey City",
      "state": "NJ",
      "price_per_gallon": 3.239,
      "latitude": 40.711417,
      "longitude": -74.06476,
      "route_mile": 0.0,
      "gallons": 39.6138,
      "cost": 128.31
    }
  ],
  "route": {
    "coordinates": [
      [
        -73.938719,
        40.663098
      ],
      [
        -73.939938,
        40.663028
      ]
    ],
    "type": "LineString"
  },
  "stops_geojson": {
    "type": "FeatureCollection",
    "features": [
      {
        "type": "Feature",
        "geometry": {
          "type": "Point",
          "coordinates": [
            -74.06476,
            40.711417
          ]
        },
        "properties": {
          "stop_id": 72087,
          "name": "DELTA",
          "address": "US-9",
          "city": "Jersey City",
          "state": "NJ",
          "price_per_gallon": 3.239,
          "latitude": 40.711417,
          "longitude": -74.06476,
          "route_mile": 0.0,
          "gallons": 39.6138,
          "cost": 128.31
        }
      }
    ]
  },
  "map_url": "http://127.0.0.1:8765/map/d5ecb0b0-4262-4372-8acc-783319fc7a48/",
  "routing_api_calls": 1,
  "timing_ms": {
    "routing": 3086.4,
    "local": 61.4
  }
}
```

GeoJSON positions use longitude first. `total_cost` is the fuel bill in USD. `stop_count` counts purchases, including the initial fill, and `stop_penalty` reports the penalty used to choose the plan. Totals use unrounded purchases, so adding the displayed stops may differ by a cent. Open `map_url` to view the same route and station points. Map links expire after 30 minutes or a server restart.

| Status | Meaning |
|---|---|
| 400 | Invalid input, invalid `stop_penalty`, unknown city, or coordinates outside the 50 states and DC |
| 422 | No drivable route or the available fuel stops leave an unreachable gap |
| 502 | Routing timed out, failed, or returned unusable data |
| 503 | Station data is missing |

## How it works

- **Offline locations.** City lookups use a local gazetteer. Raw coordinates are checked against Census state polygons. City matching normalizes case, spacing, punctuation, and abbreviations such as St. and Saint.
- **One routing request.** A cache miss makes one OSRM driving request with full GeoJSON geometry. Repeated coordinates rounded to five decimal places use a one-hour cache entry. Geocoding, fuel planning, and the map endpoint make zero routing calls. Set `OSRM_BASE_URL` to change the public OSRM endpoint and `OSRM_TIMEOUT` to change the 15-second socket timeout.
- **Candidate stations.** The WSGI process loads 6,610 stations into memory. NumPy filters stations in batches, projects nearby points onto route segments, and keeps stations within 10 miles. Positions along the route are scaled to OSRM's reported road distance.
- **Fuel model.** The vehicle gets 10 MPG with a 50-gallon tank and starts empty. Stations within 10 miles of departure are treated as mile-zero options. The optimizer minimizes fuel cost plus the stop penalty multiplied by the number of purchases.
- **Optimization.** Dynamic programming tracks the cheapest way to arrive empty or leave full at each projected station. Between consecutive purchases, shifting fuel toward the cheaper stop can continue until the earlier stop leaves full, the later stop arrives empty, or a purchase disappears. The search scans reachable stations within 500 miles and keeps the cheapest option at each shared route mile. With a zero penalty, the original greedy algorithm buys enough to reach the first cheaper option within range and fills up when none is reachable. Both algorithms buy only the fuel needed for the trip.
- **Estimate limits.** Station pins are city reference points. The street address is shown for reference. The calculation excludes extra road distance to individual stations and uses the supplied price snapshot. The plan is optimal for the returned route and the projected stations in this model.
- **Map cache.** The demo uses a per-process Django cache. The HTML uses Leaflet and OpenStreetMap tiles. The browser needs network access to load those assets.

## Station data

From 8,151 CSV rows, the loader kept the lowest retail price for each OPIS stop ID. City and state matched for **6,610 of 6,738 unique stops (98.10%)**. It skipped 128 unmatched stops, including Canadian entries, and removed 1,413 duplicate rows. The bundled data takes about 4.6 MB.

To regenerate the station fixture from the supplied CSV, run the command below. Use `--verbosity 2` to list the unmatched places. Restart the server after replacing station data to reload the in-memory index.

```bash
python manage.py load_stations \
  --csv original/fuel-prices-for-be-assessment.csv \
  --write-fixture data/stations.json.gz
```

The gazetteer uses 2025 Census places first and fills missing keys with populated places from GeoNames. Within a source, duplicate keys prefer greater land area (Census) or population (GeoNames). The geography rebuild script takes three local ZIP archives in order. [Census Places Gazetteer](https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_Gaz_place_national.zip), [GeoNames US dump](https://download.geonames.org/export/dump/US.zip), [Census state boundaries](https://www2.census.gov/geo/tiger/GENZ2025/kml/cb_2025_us_state_500k.zip).

```bash
python -m data.build_gazetteer 2025_Gaz_place_national.zip US.zip cb_2025_us_state_500k.zip
```

The bundled gazetteer adapts GeoNames data under CC BY 4.0. [GeoNames licensing](https://www.geonames.org/export), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Live measurements

One cold-cache run of the Postman collection with Newman, against the public OSRM endpoint on December 10, 2026, with the default $25 stop penalty.

| Trip | Miles | Gallons | Stops | Fuel cost | OSRM calls | Routing | Local | End to end |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| New York to Los Angeles | 2,810.492 | 281.0492 | 7 | $865.76 | 1 | 3,086.4 ms | 61.4 ms | 3,203 ms |
| Chicago to Houston | 1,083.114 | 108.3114 | 3 | $329.84 | 1 | 2,015.4 ms | 20.5 ms | 2,051 ms |
| Dallas to Austin | 194.624 | 19.4624 | 1 | $55.74 | 1 | 823.4 ms | 6.9 ms | 836 ms |

The same routes with `stop_penalty=0` used 20, 10, and 2 stops and cost $852.66, $318.14, and $53.78 in fuel, respectively.

`timing_ms.local` includes parsing, corridor search, optimization, and map caching. It excludes OSRM and response serialization. `timing_ms.routing` measures the OSRM fetch and decoding.
