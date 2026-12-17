"""Fixed demo catalog: item types, collection points, shelters, priorities.

All names are synthetic. Keeping the catalog closed lets the API reject
unknown values instead of storing typos as new categories.
"""

from __future__ import annotations

from enum import Enum


class ItemType(str, Enum):
    BLANKET = "blanket"
    JACKET = "jacket"
    SWEATER = "sweater"


class Priority(str, Enum):
    URGENT = "urgent"
    HIGH = "high"
    NORMAL = "normal"


# Lower rank is served first by the allocator.
PRIORITY_RANK: dict[str, int] = {Priority.URGENT.value: 0, Priority.HIGH.value: 1, Priority.NORMAL.value: 2}

COLLECTION_POINTS: dict[str, str] = {
    "central": "Central Hall",
    "north": "North Depot",
}

SHELTERS: dict[str, str] = {
    "shelter-a": "Riverside Night Shelter",
    "shelter-b": "Old Town Family Shelter",
    "shelter-c": "Eastgate Community Hall",
}

# Demo bounds: large enough for any real drive, small enough to catch typos.
MAX_QUANTITY = 10_000
MAX_DONATION_ROWS = 20
