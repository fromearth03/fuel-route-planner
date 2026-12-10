"""Minimum-cost fuel purchases for a fixed route and projected station positions."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from itertools import chain


MILES_PER_GALLON = 10
MAX_RANGE_MILES = 500
DEFAULT_STOP_PENALTY_USD = 25.0
EPSILON = 1e-8


@dataclass(frozen=True)
class Candidate:
    stop_id: int
    mile: float
    price: float


@dataclass(frozen=True)
class Purchase:
    candidate: Candidate
    gallons: float

    @property
    def cost(self):
        return self.gallons * self.candidate.price


@dataclass(frozen=True)
class _Plan:
    key: tuple[float, int]
    purchase: Purchase | None = None
    previous: "_Plan | None" = None


class UnreachableRoute(ValueError):
    pass


def optimize_fuel(total_miles, candidates, stop_penalty=DEFAULT_STOP_PENALTY_USD):
    if total_miles <= EPSILON:
        return []

    # Keep the cheapest option wherever several stations share a route mile.
    stations = {}
    for candidate in candidates:
        if 0 <= candidate.mile < total_miles:
            current = stations.get(candidate.mile)
            if current is None or (candidate.price, candidate.stop_id) < (current.price, current.stop_id):
                stations[candidate.mile] = candidate
    if 0 not in stations:
        raise UnreachableRoute("No fuel station near the start for an empty tank.")

    ordered = sorted(stations.values(), key=lambda candidate: candidate.mile)
    ordered.append(Candidate(-1, total_miles, 0))
    for current, following in zip(ordered, ordered[1:]):
        gap = following.mile - current.mile
        if gap > MAX_RANGE_MILES + EPSILON:
            raise UnreachableRoute(
                f"No fuel station bridges the {gap:.1f}-mile gap after route mile {current.mile:.1f}."
            )

    if stop_penalty == 0:
        return _fuel_only_plan(ordered)
    return _plan_with_stop_penalty(ordered, stop_penalty)


def _fuel_only_plan(ordered):
    # A monotonic stack finds the first strictly cheaper station for every stop.
    cheaper = [None] * len(ordered)
    stack = []
    for index in range(len(ordered) - 1, -1, -1):
        while stack and ordered[stack[-1]].price >= ordered[index].price:
            stack.pop()
        if stack:
            cheaper[index] = stack[-1]
        stack.append(index)

    fuel_miles = 0.0
    purchases = []
    for index, station in enumerate(ordered[:-1]):
        target_miles = MAX_RANGE_MILES
        if cheaper[index] is not None:
            target_miles = min(MAX_RANGE_MILES, ordered[cheaper[index]].mile - station.mile)
        purchase_miles = max(0.0, target_miles - fuel_miles)
        if purchase_miles > EPSILON:
            purchases.append(Purchase(station, purchase_miles / MILES_PER_GALLON))
        fuel_miles = max(0.0, fuel_miles + purchase_miles - (ordered[index + 1].mile - station.mile))
    return purchases


def _plan_with_stop_penalty(ordered, stop_penalty):
    """Find the cheapest plan using empty arrivals and full departures."""
    miles = [station.mile for station in ordered]
    # Above the largest possible fuel bill, one fewer stop always wins. Bound
    # the penalty for calculations so even a very large override stays finite.
    max_fuel_cost = miles[-1] / MILES_PER_GALLON * max(station.price for station in ordered)
    stop_penalty = min(stop_penalty, max_fuel_cost + 1)

    # Between purchases, shift fuel to the cheaper stop until one purchase
    # disappears, the earlier stop leaves full, or the later stop arrives empty.
    # Equal prices allow the same shift at zero cost.
    empty = [None] * len(ordered)
    full = [None] * len(ordered)
    empty[0] = _Plan((0.0, 0))
    for index, station in enumerate(ordered[:-1]):
        mile = station.mile
        price_per_mile = station.price / MILES_PER_GALLON
        first = bisect_left(miles, mile - MAX_RANGE_MILES - EPSILON, hi=index)
        arrivals = (
            (max(0.0, MAX_RANGE_MILES - (mile - miles[earlier])), full[earlier])
            for earlier in range(first, index) if full[earlier] is not None
        )
        arrival_fuel, arrival = next(arrivals, (MAX_RANGE_MILES, None))
        best = empty[index]
        best_key = best.key if best is not None else (float("inf"), 0)
        best_fuel = 0.0

        end = bisect_right(miles, mile + MAX_RANGE_MILES + EPSILON, lo=index + 1)
        for following in chain(range(index + 1, end), (None,)):
            # Reach a later station empty, or leave this station with a full tank.
            target = MAX_RANGE_MILES if following is None else min(MAX_RANGE_MILES, miles[following] - mile)
            # Targets and arrival fuel both increase. Once an arrival permits a
            # purchase, it remains eligible and we can reuse its adjusted score.
            while arrival_fuel < target:
                adjusted_key = (arrival.key[0] - arrival_fuel * price_per_mile, arrival.key[1])
                if adjusted_key < best_key:
                    best, best_key, best_fuel = arrival, adjusted_key, arrival_fuel
                arrival_fuel, arrival = next(arrivals, (MAX_RANGE_MILES, None))
            if best is None:
                continue

            key = (best_key[0] + target * price_per_mile + stop_penalty, best_key[1] + 1)
            if following is None or empty[following] is None or key < empty[following].key:
                purchase = Purchase(station, (target - best_fuel) / MILES_PER_GALLON)
                plan = _Plan(key, purchase, best)
                if following is None:
                    full[index] = plan
                else:
                    empty[following] = plan

    purchases = []
    plan = empty[-1]
    while plan.purchase is not None:
        purchases.append(plan.purchase)
        plan = plan.previous
    return purchases[::-1]
