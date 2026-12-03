"""Source-traceable bicycle LTS and pedestrian segment PLTS classifications."""

from collections import defaultdict
import re


SOURCE = {
    "bike": "https://github.com/mbonsma/LTS-OSM/blob/main/lts_functions.py",
    "walk": "https://rosap.ntl.bts.gov/view/dot/77204/dot_77204_DS1.pdf#page=32",
}


def number(value, units=False):
    if value is None:
        return None
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(km/h|mph|m|ft)?\s*", str(value), re.I)
    if not match:
        return None
    value = float(match[1])
    suffix = (match[2] or "").lower()
    if suffix == "mph":
        return value * 1.609344
    if suffix == "ft" and units:
        return value * 0.3048
    return value


def bicycle_segment(tags):
    """Replicate LTS-OSM decision order when its required OSM inputs are known."""
    highway = tags.get("highway", "")
    cycleway = [v for k, v in tags.items() if k.startswith("cycleway")]
    if (tags.get("bicycle") == "no" or tags.get("access") == "no"
            or highway in {"motorway", "motorway_link", "proposed"}
            or (tags.get("footway") == "sidewalk" and highway in {"footway", "path"}
                and tags.get("bicycle") != "yes")):
        return None, "cycling_excluded"
    if (highway in {"cycleway", "path"} or (highway == "footway" and tags.get("footway") != "crossing")
            or any(value in {"track", "opposite_track"} for value in cycleway)):
        # OSM tracks on one side do not establish access in both directions.
        if highway not in {"cycleway", "path", "footway"}:
            return None, "directional_track_unknown"
        return 1, "separated_path"
    if tags.get("motor_vehicle") == "no" or highway == "pedestrian":
        return 1, "mixed_motor_vehicle_restricted"
    if highway == "footway" and tags.get("footway") == "crossing":
        return 2, "mapped_footway_crossing"
    if highway == "track" or (highway == "service" and tags.get("service") == "alley"):
        return 2, "mixed_service_or_track"

    speed = number(tags.get("maxspeed"))
    lanes = number(tags.get("lanes"))
    has_lane = any(v in {"crossing", "lane", "left", "opposite", "opposite_lane", "right", "yes"}
                   for v in cycleway) or tags.get("shoulder:access:bicycle") == "yes"
    if has_lane:
        parking_tags = [v for k, v in tags.items() if k.startswith("parking")]
        parking = any(v in {"yes", "parallel", "perpendicular", "diagonal", "marked"} for v in parking_tags)
        known_no_parking = tags.get("parking:both") == "no" or tags.get("parking:lane:both") == "no"
        width = number(tags.get("width"), units=True)
        if speed is None or lanes is None or width is None or (not parking and not known_no_parking):
            return None, "bike_lane_inputs_unknown"
        if lanes >= 3 and speed <= 56:
            return 3, "b2" if parking else "c3"
        if parking:
            if width <= 4.1: return 3, "b3"
            if width <= 4.25: return 2, "b4"
            if width <= 4.5 and speed <= 40 and highway == "residential": return 2, "b5"
            if 40 < speed <= 50: return 2, "b6"
            if 50 < speed <= 56: return 3, "b7"
            if speed > 56: return 4, "b8"
            if highway != "residential": return 3, "b9"
            return 1, "b1"
        if width <= 1.7: return 2, "c4"
        if 50 < speed <= 56: return 3, "c5"
        if speed > 56: return 4, "c6"
        if highway != "residential": return 3, "c7"
        return 1, "c1"
    if speed is None:
        return None, "speed_unknown"
    if highway == "service" and ((tags.get("service") in {"parking_aisle", "driveway"} and speed <= 50)
                                 or speed <= 35):
        return 2, "mixed_service"
    if speed > 50:
        return 4, "mixed_over_50"
    if lanes is None:
        return None, "lanes_unknown"
    if speed <= 40:
        if lanes <= 3:
            return (1 if highway == "residential" else 2), "mixed_le_40_le_3"
        return (3 if lanes <= 5 else 4), "mixed_le_40_many_lanes"
    if highway == "residential" and lanes < 3:
        return 2, "mixed_residential_le_50"
    return (3 if lanes <= 3 else 4), "mixed_le_50"


# Tables 5–7, each matrix is speed × sidewalk width × buffer width.
SIDEWALK_TABLES = (
    (((1,1,1,1),(1,1,1,1),(1,1,2,2),(2,2,2,3)),
     ((1,1,1,2),(1,1,2,2),(1,2,2,3),(2,3,3,4)),
     ((1,1,2,2),(1,2,2,3),(1,2,2,3),(2,3,3,4)),
     ((1,1,2,2),(1,2,2,3),(2,3,3,4),(3,3,4,4)),
     ((1,2,3,3),(2,2,3,3),(3,3,4,4),(4,4,4,4))),
    (((1,1,1,2),(1,1,2,2),(2,2,2,2),(2,3,3,3)),
     ((1,1,2,2),(1,1,2,3),(1,2,2,3),(3,3,3,4)),
     ((1,1,2,3),(1,2,2,3),(2,2,3,4),(3,3,4,4)),
     ((1,2,3,3),(2,2,3,4),(3,3,4,4),(3,4,4,4)),
     ((1,2,3,3),(2,2,3,4),(3,3,4,4),(4,4,4,4))),
    (((1,1,2,2),(1,2,2,3),(2,2,3,4),(3,3,4,4)),
     ((1,1,2,2),(1,2,3,3),(2,3,3,4),(3,4,4,4)),
     ((1,1,2,3),(1,2,2,3),(2,3,3,4),(3,4,4,4)),
     ((1,2,3,3),(2,3,3,4),(3,3,4,4),(4,4,4,4)),
     ((2,2,3,3),(2,3,3,4),(3,4,4,4),(4,4,4,4))),
)

# Controlled crossing scores by volume, control, lane band and treatment.
CONTROLLED = (
    (((1,1,1,1),(1,1,2,2),(2,2,2,2),(2,3,3,3)),
     ((1,1,1,1),(1,1,2,2),(2,2,3,3),(2,2,3,3)),
     ((1,1,1,1),(1,1,1,2),(2,2,2,3),(2,2,2,3))),
    (((1,1,1,2),(1,1,2,2),(2,2,3,3),(3,3,3,4)),
     ((1,1,1,2),(1,2,2,2),(2,2,3,3),(2,2,3,3)),
     ((1,1,1,2),(1,1,2,2),(2,2,3,3),(2,2,3,3))),
    (((1,1,2,2),(1,2,2,2),(2,3,3,3),(3,3,4,4)),
     ((1,1,2,2),(2,2,3,3),(2,3,4,4),(2,3,4,4)),
     ((1,2,2,2),(2,3,3,3),(3,3,4,4),(3,3,4,4))),
)

# Uncontrolled crossings, indexed by traffic volume, beacon, speed band, lane band and treatment.
UNCONTROLLED = (
    ((((1,1,1,1),(1,1,1,2),(2,2,2,2)),((1,1,1,2),(1,1,2,2),(2,2,3,3)),((1,2,2,2),(2,2,2,3),(2,3,3,4)),((1,2,2,3),(2,2,3,3),(3,3,3,4))),
     (((1,1,1,2),(1,2,2,2),(2,2,3,3)),((1,1,2,2),(1,2,3,3),(2,2,3,3)),((1,2,3,3),(2,3,3,3),(2,3,4,4)),((2,2,2,3),(2,3,3,4),(3,3,4,4)))),
    ((((1,1,1,2),(1,2,2,2),(2,2,3,3)),((1,2,2,3),(2,2,3,3),(2,3,3,4)),((2,2,2,3),(2,3,3,4),(3,3,4,4))),
     (((1,1,2,2),(1,2,3,3),(2,2,3,3)),((1,2,3,3),(2,3,3,3),(2,3,4,4)),((2,2,3,3),(3,3,3,4),(3,4,4,4)))),
    ((((1,2,2,2),(2,2,3,3),(2,3,3,4)),((2,2,2,3),(2,3,3,3),(3,3,4,4)),((2,2,3,3),(3,3,3,4),(3,4,4,4))),
     (((2,2,2,3),(2,2,3,3),(3,3,3,4)),((2,2,2,3),(2,3,3,3),(3,4,4,4)),((2,3,3,3),(3,3,4,4),(4,4,4,4)))),
)


def pedestrian_crossing(a):
    """Apply report Tables 8–13 to explicitly supplied crossing attributes."""
    volume, lanes = a.get("aadt"), a.get("lanes")
    control, ramps = a.get("control"), a.get("accessible_curb_ramps")
    if volume is None or lanes is None or lanes < 1 or ramps not in (True, False):
        return None, "crossing_inputs_unknown"
    traffic = 0 if volume < 2500 else 1 if volume <= 7500 else 2
    refuge, curb = a.get("refuge"), a.get("curb_extension")
    if refuge not in (True, False) or curb not in (True, False):
        return None, "crossing_treatments_unknown"
    if control in ("signal", "stop", "pedestrian_hybrid_beacon"):
        control_index = {"signal": 0, "stop": 1, "pedestrian_hybrid_beacon": 2}[control]
        lane_band = 0 if lanes <= 2 else 1 if lanes == 3 else 2 if lanes == 4 else 3
        treatment = 0 if refuge and curb else 1 if refuge else 2 if curb else 3
        score = CONTROLLED[traffic][control_index][lane_band][treatment]
        rule = f"table_{8 + traffic}"
    elif control in ("rrfb", "none"):
        speed = a.get("prevailing_speed_kmh")
        marking = a.get("high_visibility_marking")
        if speed is None or marking not in (True, False):
            return None, "crossing_speed_or_marking_unknown"
        mph = speed / 1.609344
        speed_band = (0 if mph <= 20 else 1 if mph <= 25 else 2 if mph <= 30 else 3) if traffic == 0 else (0 if mph <= 25 else 1 if mph <= 30 else 2)
        lane_band = 0 if lanes <= 2 else 1 if lanes == 3 else 2
        treatment = 0 if refuge and curb else 1 if refuge or curb else 2 if marking else 3
        score = UNCONTROLLED[traffic][0 if control == "rrfb" else 1][speed_band][lane_band][treatment]
        rule = f"table_{11 + traffic}"
    else:
        return None, "crossing_control_unknown"
    return max(score, 3) if not ramps else score, rule


def pedestrian_segment(attributes):
    """Score a surveyed segment in report units, with explicit speed in km/h and widths in metres."""
    speed = attributes.get("prevailing_speed_kmh")
    sidewalk = attributes.get("sidewalk")
    if speed is None or sidewalk not in ("yes", "no"):
        return None, "speed_or_sidewalk_unknown"
    mph = speed / 1.609344
    if sidewalk == "no":
        if mph <= 15:
            shoulder = attributes.get("shoulder_width_m")
            return (None, "shoulder_unknown") if shoulder is None else (1 if shoulder >= 8 * .3048 else 2, "table_4")
        return (3 if mph <= 25 else 4), "table_4"
    volume, width, buffer = (attributes.get(key) for key in ("aadt", "sidewalk_width_m", "buffer_width_m"))
    if volume is None or width is None or buffer is None:
        return None, "volume_sidewalk_width_or_buffer_unknown"
    traffic = 0 if volume < 2500 else 1 if volume <= 7500 else 2
    speed_index = next((i for i, limit in enumerate((20, 25, 30, 35)) if mph <= limit), 4)
    width_ft, buffer_ft = width / .3048, buffer / .3048
    wi = 0 if width_ft > 10 else 1 if width_ft >= 8 else 2 if width_ft >= 5 else 3
    bi = 0 if buffer_ft > 10 else 1 if buffer_ft >= 5 else 2 if buffer_ft >= 1 else 3
    return SIDEWALK_TABLES[traffic][speed_index][wi][bi], f"table_{traffic + 5}"


def pedestrian_tags(tags):
    """Use only explicit, unambiguous input tags for the report's segment tables."""
    sidewalk_tag = tags.get("sidewalk")
    sidewalk = "yes" if sidewalk_tag == "both" else "no" if sidewalk_tag == "no" else None
    attrs = {"sidewalk": sidewalk, "prevailing_speed_kmh": number(tags.get("maxspeed")),
             "sidewalk_width_m": number(tags.get("sidewalk:width"), units=True),
             "buffer_width_m": number(tags.get("sidewalk:buffer:width"), units=True),
             "shoulder_width_m": number(tags.get("shoulder:width"), units=True),
             "aadt": number(tags.get("traffic:volume:aadt"))}
    if tags.get("footway") == "crossing":
        return None, "crossing_requires_plts_table"
    return pedestrian_segment(attrs)


def crossing_tags(tags):
    """Map explicit crossing attributes to the report's inputs."""
    def boolean(value):
        return True if value == "yes" else False if value == "no" else None
    control_tag = tags.get("crossing:signals")
    control = "signal" if control_tag == "yes" else "none" if tags.get("crossing") == "uncontrolled" else None
    return pedestrian_crossing({
        "control": control,
        "aadt": number(tags.get("traffic:volume:aadt")),
        "lanes": number(tags.get("crossing:lanes")),
        "prevailing_speed_kmh": number(tags.get("maxspeed")),
        "refuge": boolean(tags.get("crossing:island")),
        "curb_extension": boolean(tags.get("crossing:curb_extension")),
        "high_visibility_marking": boolean(tags.get("crossing:markings:high_visibility")),
        "accessible_curb_ramps": boolean(tags.get("crossing:kerb:accessible")),
    })


def attach_lts(graph, osm):
    ways = {e["id"]: e.get("tags", {}) for e in osm["elements"] if e["type"] == "way"}
    nodes = {e["id"]: e.get("tags", {}) for e in osm["elements"] if e["type"] == "node"}
    missing = {edge["way_id"] for edge in graph["segments"]} - ways.keys()
    if missing:
        raise ValueError(f"OSM extract is missing {len(missing)} graph ways.")
    segments = []
    for edge in graph["segments"]:
        tags = ways[edge["way_id"]]
        bike, bike_rule = bicycle_segment(tags)
        walk, walk_rule = pedestrian_tags(tags)
        segments.append({**edge, "lts": {"bike": bike, "walk": walk},
                         "lts_rule": {"bike": bike_rule, "walk": walk_rule}})
    incident = defaultdict(list)
    for edge in segments:
        if "bike" in edge["modes"]:
            incident[edge["start"]].append(edge["lts"]["bike"])
            incident[edge["end"]].append(edge["lts"]["bike"])
    node_lts = {}
    for node, scores in incident.items():
        # Unknown incident links prevent applying the repository's maximum rule.
        score = max(scores) if scores and None not in scores else None
        control = nodes.get(node, {}).get("highway")
        if score is not None and control == "traffic_signals":
            score = 2 if score > 2 else 1
        elif score is not None and score <= 2 and control == "stop":
            score = 1
        node_lts[str(node)] = score
    walk_nodes = {str(node): crossing_tags(tags)[0] for node, tags in nodes.items()
                  if tags.get("highway") == "crossing"}
    return {**graph, "segments": segments, "lts_nodes": {"bike": node_lts, "walk": walk_nodes},
            "lts": {"source": SOURCE, "method": "LTS-OSM and pedestrian PLTS tables", "assumptions": "unknown values unscored"}}
