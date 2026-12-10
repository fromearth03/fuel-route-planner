"""Minimum-cost fuel purchases for a fixed route and projected station positions."""
from dataclasses import dataclass


MILES_PER_GALLON = 10
MAX_RANGE_MILES = 500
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


class UnreachableRoute(ValueError):
    pass


def optimize_fuel(total_miles, candidates):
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
