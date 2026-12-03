import unittest

from green_routes.network.osm import build_graph, directions, distance_m
from green_routes.routing.fastest import fastest_route
from green_routes.routing.greenery import environmental_routes, greenery_routes
from green_routes.routing.greenery import routes_with_lts


class FastestRouteTests(unittest.TestCase):
    def setUp(self):
        config = {
            "bounds": {"west": 77.58, "south": 12.96, "east": 77.61, "north": 12.99},
            "speed_kmh": {"walk": 4.5, "bike": 15}, "max_snap_distance_m": 100,
        }
        vertices = [(77.590, 12.970), (77.591, 12.970), (77.591, 12.971), (77.590, 12.971)]
        elements = [
            {"type": "node", "id": node, "lon": lon, "lat": lat}
            for node, (lon, lat) in enumerate(vertices, start=1)
        ]
        elements.extend([
            {"type": "way", "id": 10, "nodes": [1, 2],
             "tags": {"highway": "residential", "oneway": "yes"}},
            {"type": "way", "id": 20, "nodes": [2, 3, 4, 1],
             "tags": {"highway": "residential"}},
        ])
        self.graph = build_graph({"elements": elements}, config)
        self.west = (77.59025, 12.970)
        self.east = (77.59075, 12.970)

    def test_same_segment_snapping_and_cycling_detour(self):
        walk = fastest_route(self.graph, self.east, self.west, "walk")["properties"]
        ride = fastest_route(self.graph, self.east, self.west, "bike")["properties"]
        direct_ride = fastest_route(self.graph, self.west, self.east, "bike")["properties"]

        direct_length = distance_m(self.west, self.east)
        self.assertAlmostEqual(walk["distance_m"], direct_length, places=2)
        self.assertAlmostEqual(direct_ride["duration_seconds"], direct_length * 3.6 / 15, places=2)
        self.assertEqual(walk["segment_ids"], ["10:0"])
        self.assertEqual(ride["segment_ids"], ["10:0", "20:0", "20:1", "20:2", "10:0"])
        self.assertGreater(ride["distance_m"], walk["distance_m"])

    def test_access_overrides_and_mode_specific_direction(self):
        self.assertEqual(directions({"highway": "footway", "access": "private", "foot": "yes"}, "walk"),
                         (True, True))
        self.assertEqual(directions({"highway": "footway", "access": "private", "foot": "yes"}, "bike"),
                         (False, False))
        self.assertEqual(directions({"highway": "residential", "oneway": "-1"}, "bike"), (False, True))
        self.assertEqual(directions({"highway": "residential", "oneway": "yes", "oneway:bicycle": "no"},
                                    "bike"), (True, True))

    def test_rejects_outside_study_area(self):
        with self.assertRaisesRegex(ValueError, "Origin is outside"):
            fastest_route(self.graph, (77.57, 12.97), self.west, "walk")

    def test_greenery_sweep_keeps_fastest_and_one_distinct_detour(self):
        self.graph["greenery"] = {"source": "fixture"}
        for segment in self.graph["segments"]:
            segment["greenery_fraction"] = 0.0 if segment["way_id"] == 10 else 1.0
        origin, destination = (self.graph["nodes"][str(node)] for node in (1, 2))

        routes = greenery_routes(self.graph, origin, destination, "walk")["features"]
        self.assertEqual([route["properties"]["label"] for route in routes], ["Fastest", "Alternative 1"])
        self.assertEqual([route["properties"]["greenery_percent"] for route in routes], [0.0, 100.0])
        self.assertGreater(routes[1]["properties"]["extra_minutes"], 0)

        for segment in self.graph["segments"]:
            segment["greenery_fraction"] = None
        routes = greenery_routes(self.graph, origin, destination, "walk")["features"]
        self.assertEqual(len(routes), 1)
        self.assertIsNone(routes[0]["properties"]["greenery_percent"])

    def test_air_quality_gate_keeps_estimates_and_controls_routing(self):
        self.graph["air_quality"] = {"routing_enabled": False}
        for segment in self.graph["segments"]:
            is_direct = segment["way_id"] == 10
            segment["pm25_ug_m3"] = 40 if is_direct else 10
            segment["pm25_penalty"] = 1 if is_direct else 0
        origin, destination = (self.graph["nodes"][str(node)] for node in (1, 2))

        routes = environmental_routes(self.graph, origin, destination, "walk")["features"]
        self.assertEqual([route["properties"]["pm25_ug_m3"] for route in routes], [40])

        self.graph["air_quality"]["routing_enabled"] = True
        routes = environmental_routes(self.graph, origin, destination, "walk")["features"]
        self.assertEqual([route["properties"]["pm25_ug_m3"] for route in routes], [40, 10])
        self.assertEqual(routes[1]["properties"]["optimized_for"], "air_quality")

    def test_lts_threshold_can_add_a_known_low_stress_route(self):
        self.graph["greenery"] = {"source": "fixture"}
        self.graph["lts"] = {"method": "fixture"}
        for edge in self.graph["segments"]:
            edge["greenery_fraction"] = 0.5
            edge["lts"] = {"bike": 4 if edge["way_id"] == 10 else 1}
        self.graph["lts_nodes"] = {"bike": {"1": 1, "2": 1, "3": 1, "4": 1}, "walk": {}}
        start, end = (self.graph["nodes"][str(node)] for node in (1, 2))
        routes = routes_with_lts(self.graph, start, end, "bike")["features"]
        alternative = next(r["properties"] for r in routes if r["properties"]["optimized_for"] == "traffic_stress")
        self.assertEqual(alternative["lts_threshold"], 1)
        self.assertEqual(alternative["lts_max_segment"], 1)
        self.assertTrue(alternative["lts_intersections_evaluated"])
