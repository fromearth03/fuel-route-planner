from django.test import SimpleTestCase

from planner.locations import parse_location


class LocationTests(SimpleTestCase):
    def test_city_case_spaces_and_abbreviations(self):
        self.assertEqual(parse_location("  St.  Louis , mo "), parse_location("Saint Louis, MO"))
        self.assertEqual(parse_location("Ft. Worth, TX"), parse_location("Fort Worth, TX"))

    def test_accepts_coordinates_on_both_coasts_and_in_alaska_and_hawaii(self):
        for coordinates in (
            "40.7128,-74.0060", "37.7749,-122.4194", "61.2181,-149.9003", "21.3099,-157.8581"
        ):
            with self.subTest(coordinates=coordinates):
                self.assertEqual(parse_location(coordinates), tuple(map(float, coordinates.split(","))))

    def test_rejects_canada_mexico_ocean_and_non_finite_coordinates(self):
        for value in ("43.6532,-79.3832", "32.5149,-117.0382", "35,-70", "1e900,-74", "NaN,-74"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_location(value)

    def test_rejects_missing_state_or_unknown_city(self):
        for value in ("Chicago", "Toronto, ON", "Unknownland, IL", "Chicago, Illinois", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_location(value)
