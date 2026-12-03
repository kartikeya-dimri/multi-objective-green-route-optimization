"""Local HTTP server for the Bengaluru greenery route planner."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from math import isfinite
from pathlib import Path
from urllib.parse import urlparse

from green_routes.layers.traffic_stress import attach_traffic_stress
from green_routes.routing.greenery import environmental_routes


ROOT = Path(__file__).resolve().parents[3]
WEB = ROOT / "web"
ASSETS = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8")}


def validate_point(value):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("Choose both locations on the map.")
    if any(isinstance(x, bool) or not isinstance(x, (float, int)) or not isfinite(x) for x in value):
        raise ValueError("Locations must contain valid longitude and latitude values.")
    return value


def create_handler(graph):
    class Handler(BaseHTTPRequestHandler):
        def send_data(self, status, data, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def send_json(self, status, payload):
            self.send_data(status, json.dumps(payload, ensure_ascii=False, allow_nan=False).encode(),
                           "application/json; charset=utf-8")

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/api/config":
                self.send_json(200, {"bounds": graph["config"]["bounds"], "greenery": graph["greenery"]})
            elif path in ASSETS:
                name, content_type = ASSETS[path]
                self.send_data(200, (WEB / name).read_bytes(), content_type)
            else:
                self.send_error(404)

        def do_POST(self):
            if urlparse(self.path).path != "/api/routes":
                self.send_error(404)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 4096:
                    raise ValueError("Invalid request size.")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("Invalid route request.")
                mode = body.get("mode")
                if mode not in ("walk", "bike"):
                    raise ValueError("Choose walking or cycling.")
                origin = validate_point(body.get("origin"))
                destination = validate_point(body.get("destination"))
                routes = environmental_routes(graph, origin, destination, mode, ("greenery", "traffic_stress"))
                self.send_json(200, routes)
            except (ValueError, UnicodeError, KeyError) as error:
                self.send_json(400, {"error": str(error)})

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", type=Path, default=ROOT / "data/processed/central-bengaluru.dynamic-world.json")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--osm", type=Path, default=ROOT / "data/raw/central-bengaluru.osm.json")
    args = parser.parse_args()
    with args.graph.open(encoding="utf-8") as stream:
        graph = json.load(stream)
    if "greenery" not in graph:
        parser.error("The graph must contain a greenery layer.")
    with args.osm.open(encoding="utf-8") as stream:
        graph = attach_traffic_stress(graph, json.load(stream))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), create_handler(graph))
    print(f"Green Routes running at http://127.0.0.1:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
