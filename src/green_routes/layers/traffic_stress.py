"""Estimate traffic stress from mapped road characteristics."""

import re


TAG_KEYS = ("highway", "lanes", "maxspeed", "sidewalk", "sidewalk:left", "sidewalk:right",
            "sidewalk:both", "cycleway", "cycleway:left", "cycleway:right", "cycleway:both",
            "segregated", "footway")
BASE = {"motorway": 4, "trunk": 4, "primary": 4, "secondary": 3, "tertiary": 3,
        "unclassified": 2, "residential": 2, "service": 2, "track": 2, "road": 3,
        "living_street": 1, "pedestrian": 1, "footway": 1, "cycleway": 1, "steps": 1,
        "path": 1, "corridor": 1}
SPEED_DEFAULTS = {"motorway": 70, "trunk": 60, "primary": 50, "secondary": 40,
                  "tertiary": 30, "unclassified": 30, "residential": 30, "service": 20,
                  "living_street": 10}


def numeric(value):
    if not value:
        return None
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(km/h|kmh|mph)?\s*", str(value), re.I)
    if not match:
        return None
    number = float(match[1])
    return number * 1.609344 if (match[2] or "").lower() == "mph" else number


def stress(tags, mode):
    highway = tags.get("highway", "road").removesuffix("_link")
    level = BASE.get(highway, 3)
    if highway in {"footway", "cycleway", "path"} and tags.get("footway") == "crossing":
        return 3
    if highway in {"footway", "cycleway", "path", "steps", "corridor", "pedestrian", "living_street"}:
        return level
    lanes = numeric(tags.get("lanes"))
    speed = numeric(tags.get("maxspeed"))
    if speed is None:
        speed = SPEED_DEFAULTS.get(highway, 40)
    if lanes is not None and lanes >= 4:
        level = max(level, 4)
    elif lanes is not None and lanes >= 3:
        level = max(level, 3)
    if speed > 50:
        level = max(level, 4)
    elif speed > 30:
        level = max(level, 3)
    if mode == "walk":
        sidewalks = [tags.get(k) for k in ("sidewalk", "sidewalk:left", "sidewalk:right", "sidewalk:both")]
        if any(value in {"both", "left", "right", "yes"} for value in sidewalks):
            level = max(2, level - 1)
    else:
        # Only a facility explicitly mapped on both sides receives a reduction in both directions.
        if tags.get("cycleway:both") == "track":
            level = min(level, 2)
        elif tags.get("cycleway:both") == "lane":
            level = max(2, level - 1)
    return level


def attach_traffic_stress(graph, osm):
    ways = {way["id"]: way.get("tags", {}) for way in osm["elements"] if way["type"] == "way"}
    missing = {edge["way_id"] for edge in graph["segments"]} - ways.keys()
    if missing:
        raise ValueError(f"The source OSM extract is missing {len(missing)} graph ways.")
    segments = []
    for edge in graph["segments"]:
        tags = {key: ways[edge["way_id"]][key] for key in TAG_KEYS if key in ways[edge["way_id"]]}
        scores = {mode: stress(tags, mode) for mode in edge["modes"]}
        segments.append({**edge, "traffic_tags": tags, "traffic_stress": scores})
    return {**graph, "segments": segments, "traffic_stress": {
        "source": "OpenStreetMap road and infrastructure tags", "scale": "1–4 estimated traffic stress",
        "method": "Bengaluru pilot rules inspired by bicycle LTS", "routing_enabled": True}}
