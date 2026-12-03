"""Generate and filter least-cost routes for available environmental objectives."""

from green_routes.routing.fastest import NoRouteError, quickest_path, request_network, route_feature


SENSITIVITIES = (0.5, 1, 2, 4, 8)
MAX_ALTERNATIVES = 3
NEAR_DUPLICATE_OVERLAP = 0.9
METRICS = {
    "greenery": ("greenery_fraction", "greenery_percent", 100, None),
    "temperature": ("surface_temperature_c", "surface_temperature_c", 1, "temperature_penalty"),
    "air_quality": ("pm25_ug_m3", "pm25_ug_m3", 1, "pm25_penalty"),
    "traffic_stress": ("traffic_stress", "traffic_stress_mean", 1, None),
}


def edge_value(segment, metric, mode):
    value = segment.get(METRICS[metric][0])
    return value.get(mode) if metric == "traffic_stress" and isinstance(value, dict) else value


def edge_penalty(segment, metric, mode):
    field, _, _, penalty_field = METRICS[metric]
    if penalty_field:
        return segment.get(penalty_field)
    value = edge_value(segment, metric, mode)
    if value is None:
        return None
    return (value - 1) / 3 if metric == "traffic_stress" else 1 - value


def summarize(path, legs, duration, speed_mps, sensitivity, optimized_for, metrics, mode):
    signature = tuple((segment["id"], start, end) for (segment, _), start, end in zip(legs, path, path[1:]))
    street_lengths = {
        (segment_id, min(start, end), max(start, end)): length
        for (segment_id, start, end), (_, length) in zip(signature, legs)
    }
    values = {}
    penalties = {}
    for metric in metrics:
        raw_field, display_field, factor, _ = METRICS[metric]
        raw = [edge_value(segment, metric, mode) for segment, _ in legs]
        contributions = [edge_penalty(segment, metric, mode) for segment, _ in legs]
        times = [length / speed_mps for _, length in legs]
        values[display_field] = (sum(value * t for value, t in zip(raw, times)) * factor / duration
                                 if duration and None not in raw else None)
        penalties[metric] = (sum(value * t for value, t in zip(contributions, times))
                             if duration and None not in contributions else None)
    return {
        "path": path, "legs": legs, "duration": duration, "sensitivity": sensitivity, "optimized_for": optimized_for,
        "signature": signature, "street_lengths": street_lengths,
        "values": values, "penalties": penalties,
    }


def dominates(first, second, metrics):
    a = [first["duration"], *(first["penalties"][metric] for metric in metrics)]
    b = [second["duration"], *(second["penalties"][metric] for metric in metrics)]
    tolerance = 1e-8
    return (None not in a and None not in b and all(x <= y + tolerance for x, y in zip(a, b))
            and any(x < y - tolerance for x, y in zip(a, b)))


def overlap(first, second):
    a, b = first["street_lengths"], second["street_lengths"]
    shared = sum(a[key] for key in a.keys() & b.keys())
    union = sum(a.values()) + sum(b.values()) - shared
    return shared / union if union else 0.0


def environmental_routes(graph, origin, destination, mode, metrics=None):
    if metrics is None:
        metrics = tuple(metric for metric in METRICS if metric in graph)
    if not metrics or any(metric not in graph for metric in metrics):
        raise ValueError("Attach the environmental data to the graph before requesting alternatives.")
    routing_metrics = tuple(metric for metric in metrics if graph[metric].get("routing_enabled", True))
    adjacency, endpoints, nodes, snaps = request_network(graph, origin, destination, mode)
    speed_mps = graph["config"]["speed_kmh"][mode] / 3.6
    fastest = summarize(*quickest_path(adjacency, *endpoints, speed_mps), speed_mps, 0, None, metrics, mode)
    candidates = {fastest["signature"]: fastest}
    for metric in routing_metrics:
        for sensitivity in SENSITIVITIES:
            try:
                path, legs, duration = quickest_path(adjacency, *endpoints, speed_mps, sensitivity,
                                                     lambda segment: edge_penalty(segment, metric, mode))
            except NoRouteError:
                break
            route = summarize(path, legs, duration, speed_mps, sensitivity, metric, metrics, mode)
            candidates.setdefault(route["signature"], route)

    retained = [fastest]
    for candidate in sorted(candidates.values(), key=lambda route: route["duration"]):
        if candidate is fastest or any(dominates(other, candidate, routing_metrics) for other in candidates.values()):
            continue
        if any(overlap(candidate, route) >= NEAR_DUPLICATE_OVERLAP for route in retained):
            continue
        retained.append(candidate)
        if len(retained) == MAX_ALTERNATIVES + 1:
            break

    features = []
    for index, route in enumerate(retained):
        feature = route_feature(graph, mode, nodes, snaps, route["path"], route["legs"], route["duration"])
        feature["properties"].update({
            "label": f"Alternative {index}" if index else "Fastest",
            "extra_minutes": round(max(0.0, route["duration"] - fastest["duration"]) / 60, 3),
            "optimized_for": route["optimized_for"], "sensitivity": route["sensitivity"],
            **{key: round(value, 2) if value is not None else None for key, value in route["values"].items()},
        })
        feature["properties"].update({f"{metric}_source": graph[metric] for metric in metrics})
        if metrics == ("greenery",):
            feature["properties"]["greenery_sensitivity"] = route["sensitivity"]
        features.append(feature)
    return {"type": "FeatureCollection", "features": features}


def greenery_routes(graph, origin, destination, mode):
    return environmental_routes(graph, origin, destination, mode, ("greenery",))
