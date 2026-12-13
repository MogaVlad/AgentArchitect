"""
The limits of P118/1-2025, each next to the article it comes from.

P118/1-2025 is the Romanian fire-safety standard for buildings (Order 267/2025, Monitorul
Oficial 204 bis of 10 March 2025). It replaced P118-99 in May 2025. Official text:
https://legislatie.just.ro/Public/DetaliiDocumentAfis/295705

Scope: new above-ground civil buildings of ordinary height. Not covered: tall buildings,
underground buildings, crowded rooms (section 4.3), factories and warehouses (section 6),
existing buildings (annex 10), and the 25 % longer routes allowed with sprinklers, alarms and
smoke control together.

The limits depend on two facts about the building, which a plan gives in `building_use` and
`fire_stability_level` ("nivel de stabilitate la incendiu", I the most resistant, V the least).
"""

import math
from dataclasses import dataclass
from typing import List, Optional, Tuple

STANDARD = "P118/1-2025"
LEVELS = ("I", "II", "III", "IV", "V")

# Used when a plan doesn't give them; the validator then says so in a finding.
DEFAULT_USE, DEFAULT_LEVEL = "office", "III"


def article(number: str) -> str:
    return f"{STANDARD} Art. {number}"


ART_WAY_OUT = article("2.5.1.2")          # everyone must be able to reach the outside
ART_ROUTE_COUNT = article("2.5.3.1")      # two ways out, and when one is enough
ART_FLOW_WIDTH = article("2.5.11.1")      # widths of the lanes of people ("fluxuri")
ART_FLOW_COUNT = article("2.5.12.1")      # lanes needed = people / people per lane, rounded up
ART_ROUTE_LENGTH = article("2.5.14.1")    # how a route is measured
ART_LIGHTING = article("2.5.16.1")        # emergency lighting on escape routes
ART_CROWDED = article("4.3.5.1")          # crowded rooms have rules of their own

# Art. 2.5.11.1: clear width in metres for 1, 2, 3, 4 and 5 lanes. A width in between
# counts as the lower number of lanes.
FLOW_WIDTHS = (0.80, 1.10, 1.60, 2.10, 2.50)

ONE_ROUTE_ANY_LENGTH = 10     # Art. 2.5.3.1 (2) a: up to 10 people, one way out of any length
ONE_ROUTE_MAX_PEOPLE = 100    # Art. 2.5.3.1 (2) b: under 100 people, if the route is short enough
LENGTH_FREE_PEOPLE = 5        # Art. 2.5.1.2 (3): route lengths aren't limited for up to 5 people
CALCULATED_ABOVE = 5          # Art. 2.5.8.1: escape routes are calculated for more than 5 people
CROWDED_PEOPLE = 200          # definition 73: 200 people or more (150 above or below ground floor)...
CROWDED_PEOPLE_OTHER_FLOOR = 150
CROWDED_AREA_PER_PERSON = 4.0 # ...with 4 m² each or less


@dataclass(frozen=True)
class Use:
    label: str
    article: str                              # the article and table with the route lengths
    two_directions: Tuple[float, ...]         # longest route in metres for levels I to V
    one_direction: Tuple[float, ...]          # the same when people can only leave one way
    people_per_flow: int                      # Art. 3.1.5.6, table 51
    always_two_routes: bool = False           # Art. 2.5.3.1 (3): people who can't leave on their own


USES = {
    "residential": Use("an apartment building", article("3.2.1.12"), (50, 50, 25, 25, 12), (25, 25, 12, 12, 8), 80),
    "office": Use("an office building", article("3.2.2.9"), (45, 45, 30, 16, 10), (23, 23, 16, 10, 6), 70),
    "commercial": Use("a shop or restaurant", article("3.2.3.19"), (42, 42, 21, 15, 10), (21, 21, 15, 10, 6), 70),
    # Table 67: patients are moved by stretcher or wheelchair. Table 68: they aren't.
    "hospital": Use("a hospital", article("3.2.4.8"), (38, 38, 18, 12, 8), (18, 18, 12, 8, 6), 50, True),
    "clinic": Use("a clinic", article("3.2.4.8"), (40, 40, 24, 15, 10), (20, 20, 16, 10, 6), 50),
    "culture": Use("a cultural building", article("3.2.5.8"), (40, 40, 30, 15, 10), (20, 20, 16, 10, 6), 70),
    "preschool": Use("a nursery school", article("3.2.6.11"), (20, 20, 15, 12, 10), (20, 20, 15, 10, 8), 50, True),
    "school": Use("a school", article("3.2.6.11"), (30, 30, 25, 12, 10), (20, 20, 15, 10, 8), 70),
    "university": Use("a university", article("3.2.6.11"), (50, 40, 30, 20, 15), (25, 20, 15, 12, 10), 70),
    "hotel": Use("a hotel", article("3.2.7.5"), (40, 40, 30, 15, 10), (20, 20, 16, 10, 6), 80),
    "worship": Use("a place of worship", article("3.2.8.5"), (50, 50, 30, 25, 15), (25, 25, 15, 12, 10), 70),
    "sport": Use("a sports building", article("3.2.9.6"), (100, 100, 75, 50, 25), (50, 50, 30, 25, 15), 70),
}


@dataclass(frozen=True)
class Limits:
    """What P118 asks of one building."""
    use: str
    level: str
    missing: Tuple[str, ...]      # plan fields that weren't given or aren't known
    label: str
    article: str
    two_directions: float
    one_direction: float
    people_per_flow: int
    always_two_routes: bool


def limits_for(plan: dict) -> Limits:
    use = str(plan.get("building_use") or "").strip().lower()
    level = str(plan.get("fire_stability_level") or "").strip().upper()
    missing = tuple(name for name, ok in (("building_use", use in USES), ("fire_stability_level", level in LEVELS)) if not ok)
    use = use if use in USES else DEFAULT_USE
    level = level if level in LEVELS else DEFAULT_LEVEL
    u, i = USES[use], LEVELS.index(level)
    return Limits(use, level, missing, f"{u.label} of level {level}", u.article,
                  float(u.two_directions[i]), float(u.one_direction[i]), u.people_per_flow, u.always_two_routes)


def flows(width: Optional[float]) -> int:
    """How many lanes of people fit side by side.
    ponytail: the standard's list stops at 5 lanes (2.50 m), so a wider opening counts as 5."""
    return sum(1 for w in FLOW_WIDTHS if width is not None and width >= w - 1e-9)


def flows_needed(people: float, limits: Limits) -> int:
    """Art. 2.5.12.1: people divided by people per lane, rounded up."""
    return math.ceil(round(people, 1) / limits.people_per_flow)


def width_for(lanes: int) -> float:
    """The clear width for a number of lanes, from 1 to 5."""
    return FLOW_WIDTHS[min(max(lanes, 1), len(FLOW_WIDTHS)) - 1]


def lanes_text(lanes: int) -> str:
    return "1 lane" if lanes == 1 else f"{lanes} lanes"


def widths_text(widths: List[float]) -> str:
    return ", ".join(f"{w:g} m" for w in widths)
