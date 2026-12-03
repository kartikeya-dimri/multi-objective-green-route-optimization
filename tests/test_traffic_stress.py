import unittest

from green_routes.layers.traffic_stress import bicycle_segment, pedestrian_crossing, pedestrian_segment


class PublishedLtsTests(unittest.TestCase):
    def test_mixed_bicycle_source_rule_order(self):
        self.assertEqual(bicycle_segment({"highway": "residential", "lanes": "3", "maxspeed": "40"}),
                         (1, "mixed_le_40_le_3"))
        self.assertEqual(bicycle_segment({"highway": "primary", "lanes": "3", "maxspeed": "50"}),
                         (3, "mixed_le_50"))
        self.assertEqual(bicycle_segment({"highway": "residential", "maxspeed": "60"}),
                         (4, "mixed_over_50"))
        self.assertIsNone(bicycle_segment({"highway": "residential"})[0])

    def test_bicycle_facility_inputs_and_direction_unknown(self):
        self.assertEqual(bicycle_segment({"highway": "cycleway"})[0], 1)
        self.assertIsNone(bicycle_segment({"highway": "primary", "cycleway:right": "track"})[0])
        self.assertIsNone(bicycle_segment({"highway": "primary", "cycleway": "lane", "lanes": "2", "maxspeed": "40"})[0])

    def test_pedestrian_published_segment_tables(self):
        self.assertEqual(pedestrian_segment({"sidewalk": "no", "prevailing_speed_kmh": 40})[0], 3)
        self.assertIsNone(pedestrian_segment({"sidewalk": "yes", "prevailing_speed_kmh": 40})[0])
        attrs = {"sidewalk": "yes", "prevailing_speed_kmh": 35, "aadt": 5000,
                 "sidewalk_width_m": 6 * .3048, "buffer_width_m": 0}
        self.assertEqual(pedestrian_segment(attrs), (3, "table_6"))

    def test_pedestrian_crossing_control_and_ramps(self):
        attrs = {"aadt": 1000, "lanes": 4, "control": "signal", "refuge": False,
                 "curb_extension": False, "accessible_curb_ramps": True}
        self.assertEqual(pedestrian_crossing(attrs), (2, "table_8"))
        attrs["accessible_curb_ramps"] = False
        self.assertEqual(pedestrian_crossing(attrs), (3, "table_8"))
        del attrs["aadt"]
        self.assertIsNone(pedestrian_crossing(attrs)[0])


if __name__ == "__main__":
    unittest.main()
