"""Build the pilot network and export routes as GeoJSON."""

import argparse
import json
import os
import shlex
from pathlib import Path

from green_routes.layers.air_quality import load_air_quality
from green_routes.network.osm import MODES, build_graph
from green_routes.routing.fastest import fastest_route
from green_routes.routing.greenery import environmental_routes, greenery_routes


def read_json(path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def write_json(path, payload):
    with path.open("w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, separators=(",", ":"))
        stream.write("\n")


def openaq_api_key():
    key = os.getenv("OPENAQ_API_KEY")
    if key:
        return key
    dotenv = Path(".env")
    if dotenv.is_file():
        for line in dotenv.read_text(encoding="utf-8").splitlines():
            name, separator, value = line.strip().removeprefix("export ").partition("=")
            if separator and name.strip() == "OPENAQ_API_KEY":
                parts = shlex.split(value, comments=True)
                if len(parts) == 1 and parts[0]:
                    return parts[0]
    raise ValueError("Set OPENAQ_API_KEY in the environment or the project’s .env file.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="Build a graph from OpenStreetMap JSON.")
    build.add_argument("--osm", type=Path, required=True)
    build.add_argument("--config", type=Path, required=True)
    build.add_argument("--output", type=Path, required=True)

    greenery = commands.add_parser("attribute-greenery", help="Attach land-cover data to the graph.")
    greenery.add_argument("--graph", type=Path, required=True)
    greenery.add_argument("--raster", type=Path, required=True)
    greenery.add_argument("--source", choices=("dynamic-world", "esri"), required=True)
    greenery.add_argument("--period", required=True, help="Raster observation period for attribution.")
    greenery.add_argument("--output", type=Path, required=True)

    air = commands.add_parser("attribute-air-quality", help="Attach a dated daily PM2.5 surface.")
    air.add_argument("--graph", type=Path, required=True)
    air_input = air.add_mutually_exclusive_group(required=True)
    air_input.add_argument("--archive", type=Path)
    air_input.add_argument("--openaq-api", action="store_true")
    air.add_argument("--date", help="Local YYYY-MM-DD date. Defaults to yesterday in Bengaluru.")
    air.add_argument("--reference-graph", type=Path, help="Reuse previously calculated PM2.5 normalization bounds.")
    air.add_argument("--output", type=Path, required=True)

    audit = commands.add_parser("audit-temperature", help="Validate ECOSTRESS offsets against held-out overpasses.")
    audit.add_argument("--graph", type=Path, required=True)
    audit.add_argument("--ecostress", type=Path, required=True)
    audit.add_argument("--output", type=Path, required=True)

    temperature = commands.add_parser("attribute-temperature", help="Attach an estimated LST snapshot for a departure time.")
    temperature.add_argument("--graph", type=Path, required=True)
    temperature.add_argument("--ecostress", type=Path, required=True)
    temperature.add_argument("--copernicus", type=Path, required=True)
    temperature.add_argument("--departure", required=True, help="ISO timestamp, interpreted as IST if no offset is given.")
    temperature.add_argument("--output", type=Path, required=True)

    route = commands.add_parser("route", help="Find the fastest route and optionally greenery alternatives.")
    route.add_argument("--graph", type=Path, required=True)
    route.add_argument("--origin", nargs=2, type=float, metavar=("LON", "LAT"), required=True)
    route.add_argument("--destination", nargs=2, type=float, metavar=("LON", "LAT"), required=True)
    route.add_argument("--mode", choices=MODES, required=True)
    objective = route.add_mutually_exclusive_group()
    objective.add_argument("--greenery", action="store_true", help="Generate alternatives for greenery only.")
    objective.add_argument("--environment", action="store_true", help="Generate alternatives for all attached layers.")
    route.add_argument("--output", type=Path)

    args = parser.parse_args()
    try:
        if args.command == "build":
            graph = build_graph(read_json(args.osm), read_json(args.config))
            write_json(args.output, graph)
            print(f"Built {len(graph['segments']):,} segments and {len(graph['nodes']):,} nodes.")
        elif args.command == "attribute-greenery":
            try:
                from green_routes.layers.greenery import attribute_greenery
            except ModuleNotFoundError as error:
                raise ValueError("Install the raster dependencies with pip install -r requirements-gis.txt.") from error
            graph = attribute_greenery(read_json(args.graph), args.raster, args.source, args.period)
            write_json(args.output, graph)
            covered = sum(segment["greenery_fraction"] is not None for segment in graph["segments"])
            print(f"Attached greenery to {covered:,} of {len(graph['segments']):,} segments.")
        elif args.command == "attribute-air-quality":
            api_key = openaq_api_key() if args.openaq_api else None
            if args.openaq_api and not args.reference_graph:
                raise ValueError("Pass --reference-graph to reuse the PM2.5 bounds from an archived reference period.")
            reference = (read_json(args.reference_graph)["air_quality"]["reference"]
                         if args.reference_graph else None)
            graph = load_air_quality(read_json(args.graph), args.date, args.archive, api_key, reference)
            write_json(args.output, graph)
            metadata = graph["air_quality"]
            print(f"Attached PM2.5 for {metadata['date_ist']} IST from {len(metadata['stations'])} stations.")
        elif args.command in {"audit-temperature", "attribute-temperature"}:
            try:
                from green_routes.layers.temperature import attribute_temperature, fit_ecostress
            except ModuleNotFoundError as error:
                raise ValueError("Install the raster dependencies with pip install -r requirements-gis.txt.") from error
            graph = read_json(args.graph)
            if args.command == "audit-temperature":
                _, result = fit_ecostress(graph, args.ecostress)
            else:
                result = attribute_temperature(graph, args.ecostress, args.copernicus, args.departure)
            write_json(args.output, result)
            print(f"Wrote {args.output}.")
        else:
            find_routes = greenery_routes if args.greenery else fastest_route
            if args.environment:
                find_routes = environmental_routes
            feature = find_routes(read_json(args.graph), args.origin, args.destination, args.mode)
            if args.output:
                write_json(args.output, feature)
            else:
                print(json.dumps(feature, ensure_ascii=False))
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
