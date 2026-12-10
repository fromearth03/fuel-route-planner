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
        ], stop_penalty=0)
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

    def test_default_penalty_skips_tiny_purchases_and_allows_a_final_top_up(self):
        stations = [
            Candidate(1, 0, 3.5), Candidate(2, 10, 3.4), Candidate(3, 20, 3.3),
            Candidate(4, 490, 3.2), Candidate(5, 990, 3.1),
        ]
        fuel_only = optimize_fuel(1010, stations, stop_penalty=0)
        self.assertEqual([stop.gallons for stop in fuel_only], [1, 1, 47, 50, 2])
        plan = optimize_fuel(1010, stations)
        self.assertEqual([stop.candidate.stop_id for stop in plan], [1, 4, 5])
        self.assertEqual([stop.gallons for stop in plan], [49, 50, 2])
        self.assertTrue(all(stop.gallons >= 5 for stop in plan[:-1]))
        self.assertGreater(sum(stop.cost for stop in plan), sum(stop.cost for stop in fuel_only))

    def test_default_penalty_keeps_a_bridge_beside_a_cheaper_station(self):
        plan = optimize_fuel(995, [Candidate(1, 0, 3), Candidate(2, 490, 2.75), Candidate(3, 499, 3)])
        self.assertEqual([stop.candidate.stop_id for stop in plan], [1, 3])
        self.assertEqual([stop.gallons for stop in plan], [49.9, 49.6])

    def test_very_large_penalty_prefers_fewer_stops_then_lower_fuel_cost(self):
        stations = [Candidate(1, 0, 15), Candidate(2, 100, 10), Candidate(3, 300, 10), Candidate(4, 550, 1)]
        self.assertEqual(len(optimize_fuel(600, stations)), 3)
        plan = optimize_fuel(600, stations, stop_penalty=1e308)
        self.assertEqual([stop.candidate.stop_id for stop in plan], [1, 2])
        self.assertEqual(sum(stop.cost for stop in plan), 650)

    def test_matches_exhaustive_fuel_levels(self):
        stations = [
            Candidate(1, 0, 3), Candidate(2, 210, 2), Candidate(3, 430, 5),
            Candidate(4, 660, 4), Candidate(5, 950, 2), Candidate(6, 1140, 3),
        ]
        finish = Candidate(-1, 1250, 0)
        for penalty in (0, 1, 25, 100):
            with self.subTest(penalty=penalty):
                # Enumerate every feasible whole-gallon purchase. The station
                # spacing and tank size are whole gallons in this fixture.
                costs = {0: 0}
                for station, following in zip(stations, [*stations[1:], finish]):
                    needed = (following.mile - station.mile) // 10
                    next_costs = {}
                    for on_arrival, cost in costs.items():
                        for departure in range(max(on_arrival, needed), 51):
                            bought = departure - on_arrival
                            fuel_left = departure - needed
                            score = cost + bought * station.price + (penalty if bought else 0)
                            next_costs[fuel_left] = min(score, next_costs.get(fuel_left, float("inf")))
                    costs = next_costs
                plan = optimize_fuel(finish.mile, stations, stop_penalty=penalty)
                self.assertEqual(sum(stop.cost for stop in plan) + len(plan) * penalty, costs[0])
                self.assertEqual(sum(stop.gallons for stop in plan), 125)
                fuel = 0
                previous_mile = 0
                for stop in plan:
                    fuel -= (stop.candidate.mile - previous_mile) / 10
                    self.assertGreaterEqual(fuel, 0)
                    fuel += stop.gallons
                    self.assertLessEqual(fuel, 50)
                    previous_mile = stop.candidate.mile

