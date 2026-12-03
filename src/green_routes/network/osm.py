"""Build a bounded active-travel graph from OpenStreetMap JSON."""

from math import asin, cos, radians, sin, sqrt

from green_routes.layers.traffic_stress import TAG_KEYS


MODES = {"walk": "foot", "bike": "bicycle"}
ROAD_CLASSES = {
    "primary", "secondary", "tertiary", "unclassified", "residential",
    "living_street", "service", "track", "path", "road",
}
HIGHWAY_DEFAULTS = {
    "walk": ROAD_CLASSES | {"footway", "pedestrian", "steps", "corridor"},
    "bike": ROAD_CLASSES | {"cycleway"},
}
RESTRICTED = {"no", "private", "customers", "delivery", "agricultural", "forestry", "permit"}
ALLOWED = {"yes", "designated", "permissive", "official"}
NON_ROUTABLE = {"construction", "proposed", "abandoned", "raceway", "platform"}
FORWARD_ONLY = {"yes", "true", "1"}
ATTRIBUTION = "© OpenStreetMap contributors (https://www.openstreetmap.org/copyright)"


def distance_m(a, b):
    """Great-circle distance between two (longitude, latitude) positions."""
    lon_a, lat_a = map(radians, a)
    lon_b, lat_b = map(radians, b)
    haversine = sin((lat_b - lat_a) / 2) ** 2 + (
        cos(lat_a) * cos(lat_b) * sin((lon_b - lon_a) / 2) ** 2
    )
    return 2 * 6_371_008.8 * asin(sqrt(min(1, haversine)))


def in_bounds(point, bounds):
    lon, lat = point
    return bounds["west"] <= lon <= bounds["east"] and bounds["south"] <= lat <= bounds["north"]


def access_allowed(tags, mode, default, direction=None):
    keys = ["access"]
    if mode == "bike":
        keys.append("vehicle")
    keys.append(MODES[mode])
    for key in reversed(keys):
        value = tags.get(f"{key}:{direction}") if direction else None
        value = value or tags.get(key)
        if value in ALLOWED:
            return True
        if value in RESTRICTED or value in {"destination", "use_sidepath", "dismount"}:
            return False
    return default


def directions(tags, mode):
    highway = tags["highway"]
    default = highway.removesuffix("_link") in HIGHWAY_DEFAULTS[mode]
    if mode == "bike":
        oneway = tags.get("oneway:bicycle")
        if oneway is None:
            has_contraflow = any(
                tags.get(key, "").startswith("opposite")
                for key in ("cycleway", "cycleway:left", "cycleway:right", "cycleway:both")
            )
            implied = "yes" if tags.get("junction") == "roundabout" or highway == "motorway" else "no"
            oneway = "no" if has_contraflow else tags.get("oneway", implied)
    else:
        oneway = tags.get("oneway:foot")
        if tags.get("sidewalk") == "separate":
            default = False

    forward = oneway != "-1" and access_allowed(tags, mode, default, "forward")
    backward = oneway not in FORWARD_ONLY and access_allowed(tags, mode, default, "backward")
    return forward, backward


def node_allows(tags, mode):
    barrier = tags.get("barrier")
    if barrier in {"wall", "fence", "block"}:
        return False
    if barrier or "access" in tags or MODES[mode] in tags or (mode == "bike" and "vehicle" in tags):
        default = mode == "walk" or barrier not in {"stile", "turnstile"}
        return access_allowed(tags, mode, default)
    return True


def build_graph(osm, config):
    if not isinstance(osm.get("elements"), list) or osm.get("remark"):
        raise ValueError("Expected a complete OpenStreetMap or Overpass JSON extract with elements.")
    bounds = config["bounds"]
    extract_bounds = osm.get("bounds")
    if extract_bounds and not (
        extract_bounds["minlat"] <= bounds["south"] <= bounds["north"] <= extract_bounds["maxlat"]
        and extract_bounds["minlon"] <= bounds["west"] <= bounds["east"] <= extract_bounds["maxlon"]
    ):
        raise ValueError("The configured study area extends beyond the OpenStreetMap extract.")
    elements = osm["elements"]
    nodes = {
        element["id"]: element for element in elements
        if element["type"] == "node" and in_bounds((element["lon"], element["lat"]), bounds)
    }
    coordinates = {node: (record["lon"], record["lat"]) for node, record in nodes.items()}
    node_modes = {
        node: {mode for mode in MODES if node_allows(record.get("tags", {}), mode)}
        for node, record in nodes.items()
    }
    segments = []
    used_nodes = set()
    for way in elements:
        tags = way.get("tags", {})
        highway = tags.get("highway")
        if way["type"] != "way" or not highway or highway in NON_ROUTABLE or tags.get("area") == "yes":
            continue
        way_modes = {mode: directions(tags, mode) for mode in MODES}
        for index, (start, end) in enumerate(zip(way["nodes"], way["nodes"][1:])):
            if start not in coordinates or end not in coordinates:
                continue
            modes = {
                mode: pair for mode, pair in way_modes.items()
                if any(pair) and mode in node_modes[start] and mode in node_modes[end]
            }
            length = distance_m(coordinates[start], coordinates[end])
            if not modes or length == 0:
                continue
            used_nodes.update((start, end))
            segments.append({
                "id": f"{way['id']}:{index}", "way_id": way["id"], "start": start, "end": end,
                "length_m": length, "modes": modes, "highway": highway, "name": tags.get("name"),
                "traffic_tags": {key: tags[key] for key in TAG_KEYS if key in tags},
            })

    if not segments:
        raise ValueError("No routable street segments were found inside the study area.")
    return {
        "config": config, "attribution": ATTRIBUTION,
        "nodes": {str(node): coordinates[node] for node in sorted(used_nodes)},
        "segments": segments,
    }
