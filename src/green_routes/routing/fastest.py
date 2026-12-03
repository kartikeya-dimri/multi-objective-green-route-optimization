"""Find fastest routes between positions snapped to the directed street graph."""

from collections import defaultdict
from heapq import heappop, heappush
from itertools import pairwise
from math import cos, inf, radians

from green_routes.network.osm import distance_m, in_bounds


def project(point, start, end):
    """Project onto a short segment in a local longitude-scaled coordinate plane."""
    lon_scale = cos(radians(point[1]))
    dx, dy = (end[0] - start[0]) * lon_scale, end[1] - start[1]
    px, py = (point[0] - start[0]) * lon_scale, point[1] - start[1]
    fraction = min(1.0, max(0.0, (px * dx + py * dy) / (dx ** 2 + dy ** 2)))
    position = (
        start[0] + fraction * (end[0] - start[0]),
        start[1] + fraction * (end[1] - start[1]),
    )
    return fraction, position


def snap(point, eligible, nodes, bounds, max_distance, label):
    if not in_bounds(point, bounds):
        raise ValueError(f"{label} is outside the study area.")

    closest = None
    for segment in eligible:
        fraction, position = project(point, nodes[segment["start"]], nodes[segment["end"]])
        candidate = (distance_m(point, position), segment["id"], fraction, position)
        if closest is None or candidate < closest:
            closest = candidate

    if closest is None or closest[0] > max_distance:
        raise ValueError(f"{label} has no eligible street within {max_distance:g} m.")
    return closest


class NoRouteError(ValueError):
    """The eligible graph has no path between the requested endpoints."""


def quickest_path(adjacency, start, target, speed_mps, sensitivity=0, penalty=None, permitted=None):
    """Return the ordered nodes and legs of a least-cost path."""
    arrivals = {start: 0.0}
    previous = {}
    queue = [(0.0, start)]
    while queue:
        time, node = heappop(queue)
        if time > arrivals[node]:
            continue
        if node == target:
            break
        for neighbor, segment, length in adjacency[node]:
            if permitted and not permitted(node, neighbor, segment):
                continue
            cost = length / speed_mps
            if sensitivity:
                environmental_penalty = penalty(segment)
                if environmental_penalty is None:
                    continue
                cost *= 1 + sensitivity * environmental_penalty
            arrival = time + cost
            if arrival < arrivals.get(neighbor, inf):
                arrivals[neighbor] = arrival
                previous[neighbor] = (node, segment, length)
                heappush(queue, (arrival, neighbor))

    if target not in arrivals:
        raise NoRouteError("No route connects the snapped locations for this travel mode.")

    path = [target]
    legs = []
    while path[-1] != start:
        node, segment, length = previous[path[-1]]
        path.append(node)
        legs.append((segment, length))
    return path[::-1], legs[::-1], sum(length / speed_mps for _, length in legs)


def request_network(graph, origin, destination, mode):
    config = graph["config"]
    nodes = {int(node): point for node, point in graph["nodes"].items()}
    eligible = [segment for segment in graph["segments"] if mode in segment["modes"]]
    segments = {segment["id"]: segment for segment in eligible}
    snaps = [
        snap(point, eligible, nodes, config["bounds"], config["max_snap_distance_m"], label)
        for point, label in ((origin, "Origin"), (destination, "Destination"))
    ]

    # Split snapped segments in the request graph only, preserving their direction and lengths.
    splits = defaultdict(dict)
    endpoints = []
    for index, (_, segment_id, fraction, position) in enumerate(snaps, start=1):
        segment = segments[segment_id]
        if fraction == 0:
            node = segment["start"]
        elif fraction == 1:
            node = segment["end"]
        else:
            segment_splits = splits[segment_id]
            if fraction not in segment_splits:
                segment_splits[fraction] = -index
                nodes[-index] = position
            node = segment_splits[fraction]
        endpoints.append(node)

    adjacency = defaultdict(list)
    for segment in eligible:
        points = {0.0: segment["start"], 1.0: segment["end"]}
        points.update(splits.get(segment["id"], {}))
        forward, backward = segment["modes"][mode]
        for (start_fraction, start), (end_fraction, end) in pairwise(sorted(points.items())):
            length = (end_fraction - start_fraction) * segment["length_m"]
            if forward:
                adjacency[start].append((end, segment, length))
            if backward:
                adjacency[end].append((start, segment, length))

    return adjacency, endpoints, nodes, snaps


def route_feature(graph, mode, nodes, snaps, path, legs, duration):
    coordinates = [nodes[node] for node in path]
    geometry = {"type": "LineString", "coordinates": coordinates}
    if len(coordinates) == 1:
        geometry = {"type": "Point", "coordinates": coordinates[0]}
    return {
        "type": "Feature",
        "geometry": geometry,
        "properties": {
            "label": "Fastest", "mode": mode, "duration_seconds": round(duration, 3),
            "distance_m": round(sum(length for _, length in legs), 3),
            "origin_snap_m": round(snaps[0][0], 3), "destination_snap_m": round(snaps[1][0], 3),
            "segment_ids": [segment["id"] for segment, _ in legs],
            "attribution": graph["attribution"],
        },
    }


def fastest_route(graph, origin, destination, mode):
    adjacency, endpoints, nodes, snaps = request_network(graph, origin, destination, mode)
    speed_mps = graph["config"]["speed_kmh"][mode] / 3.6
    path, legs, duration = quickest_path(adjacency, *endpoints, speed_mps)
    return route_feature(graph, mode, nodes, snaps, path, legs, duration)
