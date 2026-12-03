"""Build daily Bengaluru PM2.5 estimates from reference-station measurements."""

from collections import defaultdict
import csv
from datetime import date, datetime, time, timedelta, timezone
import gzip
import json
from math import isfinite, sqrt
from statistics import mean, median
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from green_routes.network.osm import distance_m


IST = timezone(timedelta(hours=5, minutes=30))
MIN_HOURS = 18
MIN_STATIONS = 3
REFERENCE_STATIONS = (5548, 5607, 6983, 6975, 6973, 3409393, 3409388, 3409385)
SOURCE = "CPCB / KSPCB reference stations via OpenAQ"


def archive_readings(folder):
    for path in sorted(folder.glob("*.csv.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                station = int(row["location_id"])
                if station not in REFERENCE_STATIONS or row["parameter"] != "pm25" or row["units"] != "µg/m³":
                    continue
                yield (station, row["sensors_id"], (float(row["lon"]), float(row["lat"])),
                       datetime.fromisoformat(row["datetime"]).astimezone(IST), float(row["value"]))


def api_readings(day, api_key):
    """Read hourly observations for one previous local day using OpenAQ v3."""
    def get(path, **params):
        url = f"https://api.openaq.org/v3/{path}?{urlencode(params)}"
        request = Request(url, headers={"X-API-Key": api_key})
        with urlopen(request, timeout=25) as response:
            return json.load(response)["results"]

    start = datetime.combine(day, time(), IST)
    end = start + timedelta(days=1)
    for station in REFERENCE_STATIONS:
        locations = get(f"locations/{station}")
        if not locations:
            continue
        location = locations[0]
        coords = location["coordinates"]
        if coords is None:
            continue
        for sensor in location["sensors"]:
            parameter = sensor["parameter"]
            if parameter["name"] != "pm25" or parameter["units"] != "µg/m³":
                continue
            records = get(f"sensors/{sensor['id']}/hours", datetime_from=start.isoformat(),
                          datetime_to=end.isoformat(), limit=100)
            for record in records:
                stamp = datetime.fromisoformat(record["period"]["datetimeFrom"]["utc"]).astimezone(IST)
                if record["value"] is not None:
                    yield (station, str(sensor["id"]), (coords["longitude"], coords["latitude"]),
                           stamp, float(record["value"]))


def daily_stations(records):
    sensor_hours = defaultdict(set)
    for station, sensor, coords, stamp, value in records:
        if isfinite(value) and value >= 0:
            hour = stamp.replace(minute=0, second=0, microsecond=0)
            sensor_hours[(station, coords, hour, sensor)].add((stamp, value))

    station_hours = defaultdict(list)
    for (station, coords, hour, _), samples in sensor_hours.items():
        station_hours[(station, coords, hour)].append(mean(value for _, value in samples))

    days = defaultdict(dict)
    for (station, coords, hour), sensor_means in station_hours.items():
        days[hour.date()].setdefault((station, coords), []).append(median(sensor_means))
    return {
        day: [(station, coords, mean(hours), len(hours))
              for (station, coords), hours in sorted(stations.items()) if len(hours) >= MIN_HOURS]
        for day, stations in days.items()
    }


def idw(point, stations):
    weighted = []
    for _, coords, value, _ in stations:
        distance = distance_m(point, coords)
        if distance < 1:
            return value
        weighted.append((1 / distance ** 2, value))
    return sum(weight * value for weight, value in weighted) / sum(weight for weight, _ in weighted)


def weighted_percentile(values, proportion):
    ordered = sorted(values)
    threshold = sum(weight for _, weight in ordered) * proportion
    cumulative = 0.0
    for value, weight in ordered:
        cumulative += weight
        if cumulative >= threshold:
            return value
    return ordered[-1][0]


def with_penalty(values, low, high):
    if low >= high:
        return [None] * len(values)
    return [None if value is None else max(0.0, min(1.0, (value - low) / (high - low))) for value in values]


def reference_bounds(values):
    low, high = (weighted_percentile(values, p) for p in (0.05, 0.95))
    return (low, high) if low < high else (min(values)[0], max(values)[0])


def attribute_air_quality(graph, days, day, reference=None):
    stations = days.get(day, [])
    if len(stations) < MIN_STATIONS:
        raise ValueError(f"Only {len(stations)} PM2.5 stations have at least {MIN_HOURS} valid hours on {day} IST.")
    nodes = graph["nodes"]
    segments = graph["segments"]
    midpoints = [tuple(mean(pair) for pair in zip(nodes[str(edge["start"])], nodes[str(edge["end"])]))
                 for edge in segments]
    values = [idw(point, stations) for point in midpoints]
    if reference is None:
        reference_days = {d: source for d, source in days.items() if d < day and len(source) >= MIN_STATIONS}
        if not reference_days:
            raise ValueError("Provide an earlier PM2.5 reference period to fix the normalization bounds.")
        low, high = reference_bounds([(idw(point, source), edge["length_m"])
                                      for source in reference_days.values() for point, edge in zip(midpoints, segments)])
        reference = {"p05": low, "p95": high, "dates": sorted(d.isoformat() for d in reference_days)}
    penalties = with_penalty(values, reference["p05"], reference["p95"])
    validation_errors = [idw(station[1], stations[:i] + stations[i + 1:]) - station[2]
                         for i, station in enumerate(stations)]
    holdout_mae = mean(map(abs, validation_errors))
    spatial_range = max(values) - min(values)
    return {
        **graph,
        "segments": [{**edge, "pm25_ug_m3": value, "pm25_penalty": penalty}
                     for edge, value, penalty in zip(segments, values, penalties)],
        "air_quality": {
            "source": SOURCE, "date_ist": day.isoformat(), "min_hours": MIN_HOURS,
            "stations": [{"id": station, "coordinates": coords, "pm25_ug_m3": value, "hours": hours}
                         for station, coords, value, hours in stations],
            "nearest_station_max_km": max(min(distance_m(point, station[1]) for station in stations)
                                          for point in midpoints) / 1000,
            "station_holdout_mae_ug_m3": holdout_mae,
            "station_holdout_rmse_ug_m3": sqrt(mean(error ** 2 for error in validation_errors)),
            "pilot_spatial_range_ug_m3": spatial_range,
            "routing_enabled": spatial_range > holdout_mae and any(penalty is not None for penalty in penalties),
            "reference": reference,
        },
    }


def load_air_quality(graph, day_value, archive, api_key, reference):
    day = date.fromisoformat(day_value) if day_value else (datetime.now(IST).date() - timedelta(days=1))
    records = api_readings(day, api_key) if api_key else archive_readings(archive)
    result = attribute_air_quality(graph, daily_stations(records), day, reference)
    result["air_quality"]["access"] = "OpenAQ v3 API" if api_key else "OpenAQ public archive"
    return result
