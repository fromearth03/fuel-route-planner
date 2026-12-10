from django.test import SimpleTestCase

from planner.optimizer import Candidate, UnreachableRoute, optimize_fuel


class OptimizerTests(SimpleTestCase):
    def test_short_trip_buys_only_trip_fuel(self):
        plan = optimize_fuel(175, [Candidate(1, 0, 3)])
        self.assertEqual([(stop.candidate.stop_id, stop.gallons, stop.cost) for stop in plan], [(1, 17.5, 52.5)])

    def test_multiple_stops_and_exact_range(self):
        plan = optimize_fuel(1100, [Candidate(1, 0, 3), Candidate(2, 500, 4), Candidate(3, 1000, 5)])
        self.assertEqual([stop.gallons for stop in plan], [50, 50, 10])
        self.assertEqual(sum(stop.cost for stop in plan), 400)

    def test_first_cheaper_stop_minimizes_purchase_and_skips_expensive_stop(self):
        plan = optimize_fuel(620, [
            Candidate(1, 0, 4), Candidate(2, 100, 5), Candidate(3, 200, 3), Candidate(4, 400, 2),
        ])
        self.assertEqual([stop.candidate.stop_id for stop in plan], [1, 3, 4])
        self.assertEqual([stop.gallons for stop in plan], [20, 20, 22])
        self.assertEqual(sum(stop.cost for stop in plan), 184)

    def test_chooses_cheapest_at_same_mile(self):
        plan = optimize_fuel(80, [Candidate(1, 0, 3), Candidate(2, 0, 2)])
        self.assertEqual(plan[0].candidate.stop_id, 2)

    def test_gap_over_range(self):
        with self.assertRaisesMessage(UnreachableRoute, "501.0-mile gap"):
            optimize_fuel(530, [Candidate(1, 0, 3), Candidate(2, 501, 2)])

    def test_empty_tank_requires_a_start_station(self):
        with self.assertRaisesMessage(UnreachableRoute, "near the start"):
            optimize_fuel(15, [Candidate(1, 5, 3)])

    def test_zero_miles_needs_no_fuel(self):
        self.assertEqual(optimize_fuel(0, []), [])
